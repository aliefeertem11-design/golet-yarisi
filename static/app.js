/* Su Dedektifleri – Gölet Yarışı istemcisi.
   İstemci hiçbir oyun kuralına karar vermez: sunucudan gelen durumu çizer,
   kullanıcının isteğini (zar, rota, oy) sunucuya iletir. */
'use strict';

const SVGNS = 'http://www.w3.org/2000/svg';
const FOLLOW_DELAY = 45;      // küçük karakterlerin kaptanı izleme gecikmesi (ms)
const JUMP_H = 28;            // zıplama yayı yüksekliği
const DICE_SPIN_MS = 900;
const FULL_VIEW = { x: -90, y: -70, w: 1780, h: 1140 };
const FIT_VIEW = { x: 0, y: 10, w: 1640, h: 1050 };   // karelerin tamamı

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

let BOARD = null;             // { nodes: {id: node}, start, finish }
let state = null;
let session = loadSession();
let timeOffset = 0;
const offsetSamples = [];
let pollToken = 0;
let busy = false;

/* ================================================================ oturum / ağ */
function loadSession() {
  try { return JSON.parse(localStorage.getItem('golet-session')) || null; } catch (e) { return null; }
}
function saveSession(s) {
  session = s;
  try { if (s) localStorage.setItem('golet-session', JSON.stringify(s)); else localStorage.removeItem('golet-session'); } catch (e) { /* özel sekme */ }
}
function serverNow() { return Date.now() + timeOffset; }
function syncTime(serverMs, mid) {
  offsetSamples.push(serverMs - mid);
  if (offsetSamples.length > 9) offsetSamples.shift();
  const s = offsetSamples.slice().sort((a, b) => a - b);
  timeOffset = s[Math.floor(s.length / 2)];
}

async function api(path, body) {
  const t0 = Date.now();
  let r;
  try {
    r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  } catch (e) { throw new Error('Sunucuya ulaşılamadı. Wi-Fi bağlantını kontrol et.'); }
  const data = await r.json().catch(() => ({ error: 'Beklenmeyen yanıt.' }));
  if (!r.ok) { const err = new Error(data.error || 'Hata'); err.status = r.status; throw err; }
  if (data.state) syncTime(data.state.server_now, (t0 + Date.now()) / 2);
  return data;
}

async function action(path, extra) {
  if (busy || !session) return;
  busy = true; renderControls();
  try {
    const d = await api(path, Object.assign({ code: session.code, token: session.token }, extra || {}));
    if (d.state) applyState(d.state);
  } catch (e) { toast(e.message); }
  finally { busy = false; renderControls(); }
}

async function pollLoop() {
  const my = ++pollToken;
  let failures = 0;
  while (session && my === pollToken) {
    const v = state && state.code === session.code ? state.version : -1;
    const t0 = Date.now();
    try {
      const r = await fetch(`/api/state?code=${encodeURIComponent(session.code)}&token=${encodeURIComponent(session.token)}&v=${v}`, { cache: 'no-store' });
      if (my !== pollToken) return;
      if (r.status === 401 || r.status === 404) {
        const d = await r.json().catch(() => ({}));
        toast(d.error || 'Oda bulunamadı.');
        leave(); return;
      }
      const s = await r.json();
      const t1 = Date.now();
      if (t1 - t0 < 1500) syncTime(s.server_now, (t0 + t1) / 2); else syncTime(s.server_now, t1 - 15);
      failures = 0;
      applyState(s);
    } catch (e) {
      failures++;
      if (failures === 3) toast('Bağlantı koptu, yeniden deneniyor…');
      await new Promise((res) => setTimeout(res, Math.min(4000, 600 * failures)));
    }
  }
}

function leave() {
  saveSession(null);
  pollToken++;
  state = null;
  showScreen('home');
}

/* ================================================================ ekranlar */
function showScreen(name) {
  for (const s of ['home', 'lobby', 'game']) $('#screen-' + s).hidden = s !== name;
  if (name !== 'game') $('#finish').hidden = true;
}

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { t.hidden = true; }, 3200);
}

function applyState(s) {
  if (state && state.code === s.code && s.version < state.version) return;
  const prev = state && state.code === s.code ? state : null;
  state = s;
  if (s.phase === 'lobby') {
    resetBoardRuntime();
    showScreen('lobby');
    renderLobby();
    return;
  }
  showScreen('game');
  renderDraw();
  renderCaptain();
  ensureBoard().then(() => {
    if (state !== s) return;
    syncTokens(prev, s);
    renderPanel();
    renderOverlays();
    renderControls();
  });
}

/* ================================================================ lobi */
function splitSizes(n) {
  if (n <= 0) return [];
  const k = Math.ceil(n / 4), base = Math.floor(n / k), extra = n % k;
  return Array.from({ length: k }, (_, i) => base + (i < extra ? 1 : 0));
}

function renderLobby() {
  $('#lobby-code').textContent = state.code;
  $('#lobby-url').textContent = location.host;
  $('#lobby-count').textContent = state.player_count;
  $('#lobby-split').textContent = '';
  $('#lobby-players').innerHTML = state.players.map((p) =>
    `<li class="${p === state.host ? 'host' : ''}">${esc(p)}${p === state.host ? ' ★' : ''}${p === state.me.name ? ' (sen)' : ''}</li>`).join('');
  $('#btn-start').hidden = !state.me.is_host;
  $('#lobby-wait').hidden = state.me.is_host;
  renderTeamPicker();
}

function splitInto(n, k) {
  if (n <= 0 || k <= 0) return [];
  k = Math.min(k, n);
  const base = Math.floor(n / k), extra = n % k;
  return Array.from({ length: k }, (_, i) => base + (i < extra ? 1 : 0));
}

const TEAM_COLORS = ['#19b5a5', '#ef5a4c', '#f2b51f', '#4caf50', '#8e63d2', '#f08a24', '#2f7fe0', '#e8579a', '#9a6a43', '#3a4fa8', '#7f9a2e', '#6f7f8c'];

function renderTeamPicker() {
  const n = state.player_count, k = state.team_count, host = state.me.is_host;
  $('#tp-count').textContent = k;
  $('#tp-minus').hidden = $('#tp-plus').hidden = !host;
  $('#tp-minus').disabled = busy || k <= 1;
  $('#tp-plus').disabled = busy || k >= state.max_teams;
  $('.tp-label').textContent = host ? 'Kaç takım olsun?' : 'Oda sahibinin seçtiği takım sayısı';
  const sizes = splitInto(n, k);
  $('#tp-preview').innerHTML = sizes.map((sz, i) => `<span class="tpc" style="background:${TEAM_COLORS[i]}">Takım ${i + 1}: ${sz} kişi</span>`).join('') +
    `<div class="tp-note" style="width:100%">${n} oyuncu ÷ ${k} takım = ${sizes.length ? (sizes[0] === sizes[sizes.length - 1] ? `herkes ${sizes[0]} kişilik` : `${Math.floor(n / k)} kişilik takımlar, ${n % k} takıma 1 kişi fazla`) : ''}. Takımlar oyun başlarken kurayla, kaptanlar takım içi oylamayla seçilir.</div>`;
}

/* ================================================================ harita çizimi */
const TILE_STYLE = {
  normal: ['#f1ddb3', '#c39d64'], start: ['#f4e6c4', '#c39d64'], finish: ['#f4e6c4', '#c39d64'],
  question: ['#a37ce2', '#6c48ad'], mud: ['#b98b5c', '#7a5332'], current: ['#5ca8f0', '#2d6db3'],
  whirlpool: ['#3d97c0', '#1d5d7e'], broken_bridge: ['#d4a26a', '#8a5b2d'], ice: ['#dcf4fd', '#8cc6dd'],
  pit: ['#8c7a66', '#574839'], treasure: ['#f7cf55', '#c08f16'], shortcut: ['#e3b77a', '#a3763b'],
  surprise: ['#f290c0', '#b54d80'],
};
const ARM_TINT = { left: ['#aee396', '#6aa953'], right: ['#f8c477', '#c58631'] };
const ARM_COLOR = { left: '#36c46b', right: '#f59d1d' };
const ICON_OF = {
  question: 'ic-question', mud: 'ic-mud', current: 'ic-current', whirlpool: 'ic-whirlpool',
  broken_bridge: 'ic-bridge', ice: 'ic-ice', pit: 'ic-pit', treasure: 'ic-treasure',
  shortcut: 'ic-shortcut', surprise: 'ic-surprise',
};
const LEGEND = [
  ['question', 'Su sorusu', 'Takım oylar. Doğru: +2 kare. Yanlış: yerinde kalır.'],
  ['mud', 'Çamur', '3 kare geri.'],
  ['current', 'Ters akıntı', '2 kare geri.'],
  ['whirlpool', 'Girdap', 'Geçilen en yakın soru karesine döner; yoksa 2 geri.'],
  ['broken_bridge', 'Kırık köprü', 'Sonraki tur atlanır.'],
  ['ice', 'Kaygan buz', 'Yazı: 2 ileri, tura: 2 geri.'],
  ['pit', 'Çukur', 'Soru çöz. Doğru: kal. Yanlış: 3 geri.'],
  ['treasure', 'Hazine sandığı', 'Kalkan: sonraki olumsuz etkiyi 1 kez engeller (en fazla 1).'],
  ['shortcut', 'Kestirme köprü', 'Karşıdaki çıkış karesine geçirir.'],
  ['surprise', 'Sürpriz kart', '2 ileri, 2 geri veya kalkan.'],
];

function svg(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}

// Basit tekrarlanabilir rastgele sayı (dekor için)
function seeded(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

const ICON_DEFS = `
<symbol id="ic-question" viewBox="0 0 40 40"><text x="20" y="31" text-anchor="middle" font-size="30" font-weight="900" fill="#fff" stroke="#5a35a8" stroke-width="1.5" font-family="ui-rounded, system-ui, sans-serif">?</text></symbol>
<symbol id="ic-mud" viewBox="0 0 40 40"><path d="M8 26c-4-1-3-7 2-7 0-6 7-8 10-4 3-4 11-2 10 4 5 0 6 6 1 7 1 4-5 6-8 3-3 3-9 3-11 0-3 2-7 0-4-3z" fill="#5c381e"/><circle cx="31" cy="10" r="3" fill="#5c381e"/><circle cx="9" cy="11" r="2.2" fill="#5c381e"/><ellipse cx="17" cy="21" rx="3" ry="1.6" fill="#8a5a33"/></symbol>
<symbol id="ic-current" viewBox="0 0 40 40"><g fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 9l-10 11 10 11"/><path d="M32 9l-10 11 10 11"/></g></symbol>
<symbol id="ic-whirlpool" viewBox="0 0 40 40"><path d="M20 20a2 2 0 0 1 4 0a4 4 0 0 1-8 0a6 6 0 0 1 12 0a8 8 0 0 1-16 0a10 10 0 0 1 20 0a12 12 0 0 1-24 0" fill="none" stroke="#e7fbff" stroke-width="3" stroke-linecap="round"/></symbol>
<symbol id="ic-bridge" viewBox="0 0 40 40"><g fill="#7a4a24"><rect x="4" y="12" width="6" height="18" rx="1.5"/><rect x="11" y="11" width="6" height="19" rx="1.5"/><path d="M18 12h5l-2 5 2 4-3 9h-2z"/><path d="M27 14l3-1 1 17h-6l2-6-2-4z" transform="rotate(12 28 22)"/><rect x="33" y="13" width="5" height="17" rx="1.5" transform="rotate(14 35 21)"/></g><path d="M21 7l2 4-3 2 2 3" fill="none" stroke="#d33" stroke-width="2.2" stroke-linecap="round"/></symbol>
<symbol id="ic-ice" viewBox="0 0 40 40"><g stroke="#2a85c4" stroke-width="3" stroke-linecap="round" fill="none"><path d="M20 5v30M7 12.5l26 15M7 27.5l26-15"/><path d="M16 7l4 4 4-4M16 33l4-4 4 4M7 17l5-1-2-5M33 23l-5 1 2 5M7 23l5 1-2 5M33 17l-5-1 2-5"/></g></symbol>
<symbol id="ic-pit" viewBox="0 0 40 40"><ellipse cx="20" cy="22" rx="16" ry="10" fill="#4a3c2f"/><ellipse cx="20" cy="23" rx="12" ry="7" fill="#1c140d"/><path d="M8 18q5-5 12-5t12 5" fill="none" stroke="#b7a48c" stroke-width="2"/></symbol>
<symbol id="ic-treasure" viewBox="0 0 40 40"><path d="M6 18q0-9 14-9t14 9z" fill="#a2652b"/><rect x="6" y="18" width="28" height="15" rx="2" fill="#8a5424"/><rect x="6" y="17" width="28" height="4" fill="#f5c93e"/><rect x="17" y="17" width="6" height="10" rx="1.5" fill="#f5c93e"/><circle cx="20" cy="23" r="1.6" fill="#5b3612"/><path d="M12 5l1 3M20 3v3M28 5l-1 3" stroke="#ffe066" stroke-width="2" stroke-linecap="round"/></symbol>
<symbol id="ic-shortcut" viewBox="0 0 40 40"><path d="M4 28q16-18 32 0" fill="none" stroke="#7a4a24" stroke-width="5" stroke-linecap="round"/><path d="M9 23v7M15 19v10M21 18v10M27 19v10M32 23v7" stroke="#7a4a24" stroke-width="2.5"/><path d="M14 9h12l-4-4M26 9l-4 4" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></symbol>
<symbol id="ic-surprise" viewBox="0 0 40 40"><rect x="9" y="6" width="22" height="29" rx="4" fill="#fff" stroke="#b54d80" stroke-width="2.5" transform="rotate(-8 20 20)"/><path d="M20 12l2.6 5.4 5.9.8-4.3 4.1 1 5.8-5.2-2.8-5.2 2.8 1-5.8-4.3-4.1 5.9-.8z" fill="#e8579a" transform="rotate(-8 20 20)"/></symbol>
<symbol id="ic-shield" viewBox="0 0 40 40"><path d="M20 4l13 5v9c0 9-6 15-13 18C13 33 7 27 7 18V9z" fill="#3f9be8" stroke="#fff" stroke-width="2.5"/><path d="M14 19l4 4 8-9" fill="none" stroke="#fff" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/></symbol>
<symbol id="ic-fwd" viewBox="0 0 40 40"><g fill="none" stroke="#2fae5e" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 9l10 11-10 11"/><path d="M21 9l10 11-10 11"/></g></symbol>
<symbol id="ic-back" viewBox="0 0 40 40"><g fill="none" stroke="#8d63d6" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"><path d="M30 9L20 20l10 11"/><path d="M19 9L9 20l10 11"/></g></symbol>
<symbol id="ic-clock" viewBox="0 0 40 40"><circle cx="20" cy="21" r="14" fill="#fff" stroke="#8d63d6" stroke-width="3"/><path d="M20 12v10l6 4" fill="none" stroke="#8d63d6" stroke-width="3" stroke-linecap="round"/></symbol>
<symbol id="ic-flag" viewBox="0 0 40 40"><path d="M10 4v34" stroke="#5b3612" stroke-width="3" stroke-linecap="round"/><path d="M11 5h22l-6 7 6 7H11z" fill="#ef5a4c"/></symbol>
<linearGradient id="water-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1fb3aa"/><stop offset="1" stop-color="#11807d"/></linearGradient>
`;

let boardPromise = null;
let layers = {};
let view = Object.assign({}, FIT_VIEW);

function ensureBoard() {
  if (!boardPromise) {
    boardPromise = fetch('/api/board').then((r) => r.json()).then((b) => {
      const nodes = {};
      for (const n of b.nodes) nodes[n.id] = n;
      BOARD = { nodes, start: b.start, finish: b.finish };
      drawBoard();
      buildLegend();
      requestAnimationFrame(frame);
    });
  }
  return boardPromise;
}

function node(id) { return BOARD.nodes[id]; }

function drawBoard() {
  const root = $('#board');
  root.innerHTML = '';
  const defs = svg('defs', null, root);
  defs.innerHTML = ICON_DEFS;
  layers = {};
  for (const name of ['water', 'decor', 'edges', 'tiles', 'signs', 'shadows', 'tokens', 'fx']) layers[name] = svg('g', { class: 'layer-' + name }, root);
  setView(view);
  drawWater();
  drawEdges();
  drawDecor();
  for (const n of Object.values(BOARD.nodes)) drawTile(n);
  drawSigns();
}

function drawWater() {
  const g = layers.water;
  svg('rect', { x: -400, y: -400, width: 2400, height: 1800, fill: 'url(#water-g)' }, g);
  // alçak poligon su dokusu
  const rnd = seeded(7);
  const cols = 22, rows = 14, cw = 1780 / cols, ch = 1140 / rows;
  const shades = ['#1aa59d', '#17968f', '#1fb2a8', '#14898a', '#1c9f9a', '#22b9ad'];
  const pts = [];
  for (let r = 0; r <= rows; r++) {
    pts.push([]);
    for (let c = 0; c <= cols; c++) {
      const jx = (c === 0 || c === cols) ? 0 : (rnd() - 0.5) * cw * 0.6;
      const jy = (r === 0 || r === rows) ? 0 : (rnd() - 0.5) * ch * 0.6;
      pts[r].push([FULL_VIEW.x + c * cw + jx, FULL_VIEW.y + r * ch + jy]);
    }
  }
  let d = {};
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const a = pts[r][c], b = pts[r][c + 1], e = pts[r + 1][c], f = pts[r + 1][c + 1];
    for (const tri of [[a, b, f], [a, f, e]]) {
      const col = shades[Math.floor(rnd() * shades.length)];
      (d[col] = d[col] || []).push(`M${tri[0][0].toFixed(0)} ${tri[0][1].toFixed(0)}L${tri[1][0].toFixed(0)} ${tri[1][1].toFixed(0)}L${tri[2][0].toFixed(0)} ${tri[2][1].toFixed(0)}Z`);
    }
  }
  for (const col in d) svg('path', { d: d[col].join(''), fill: col, opacity: 0.55 }, g);
  // kıyılar (harita kenarında, karelere değmez)
  const bank = (dd) => { svg('path', { d: dd, fill: '#3f8f3a' }, g); svg('path', { d: dd, fill: '#5fb14a', transform: 'translate(0,-10)' }, g); };
  bank('M-90 -70H520L470 -30Q300 20 160 0Q40 60 -10 220L-40 420L-90 460Z');
  bank('M-90 1070V700Q-30 760 -20 860Q0 990 160 1000Q300 1020 420 1070Z');
  bank('M1690 -70V120Q1640 60 1600 70Q1560 20 1500 30Q1420 -10 1300 0L1180 -70Z');
  bank('M1690 1070H1560Q1600 1000 1620 920Q1640 840 1690 800Z');
  bank('M600 1070Q650 1010 760 1000Q900 980 1000 1020Q1080 1040 1120 1070Z');
}

function drawEdges() {
  const g = layers.edges;
  for (const n of Object.values(BOARD.nodes)) {
    for (const m of n.next) {
      const b = node(m);
      const arm = b.arm || (n.arm && n.next.length === 1 && !b.arm ? null : null);
      const color = b.arm ? ARM_COLOR[b.arm] : '#f6e6c3';
      svg('line', { x1: n.x, y1: n.y + 6, x2: b.x, y2: b.y + 6, stroke: 'rgba(10,60,60,.35)', 'stroke-width': 22, 'stroke-linecap': 'round' }, g);
      svg('line', { x1: n.x, y1: n.y, x2: b.x, y2: b.y, stroke: color, 'stroke-width': 9, 'stroke-linecap': 'round', 'stroke-dasharray': '2 14', opacity: 0.9 }, g);
    }
    if (n.jump_to != null) {
      const b = node(n.jump_to);
      const len = Math.hypot(b.x - n.x, b.y - n.y);
      const ang = Math.atan2(b.y - n.y, b.x - n.x) * 180 / Math.PI;
      const br = svg('g', { transform: `translate(${n.x},${n.y}) rotate(${ang})` }, g);
      svg('rect', { x: 0, y: -15, width: len, height: 30, fill: '#8a5a2b', rx: 6, opacity: 0.95 }, br);
      for (let x = 10; x < len - 6; x += 16) svg('rect', { x, y: -17, width: 11, height: 34, rx: 3, fill: '#c99158' }, br);
      svg('line', { x1: 0, y1: -18, x2: len, y2: -18, stroke: '#5c3a19', 'stroke-width': 4 }, br);
      svg('line', { x1: 0, y1: 18, x2: len, y2: 18, stroke: '#5c3a19', 'stroke-width': 4 }, br);
    }
  }
}

function segDist(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy;
  let t = l ? ((px - ax) * dx + (py - ay) * dy) / l : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function isClear(x, y, r) {
  for (const n of Object.values(BOARD.nodes)) {
    if (Math.hypot(n.x - x, n.y - y) < 62 + r) return false;
    for (const m of n.next) { const b = node(m); if (segDist(x, y, n.x, n.y, b.x, b.y) < 30 + r) return false; }
    if (n.jump_to != null) { const b = node(n.jump_to); if (segDist(x, y, n.x, n.y, b.x, b.y) < 30 + r) return false; }
  }
  return true;
}

function drawDecor() {
  const g = layers.decor;
  const rnd = seeded(42);
  const tree = (x, y, s) => {
    if (!isClear(x, y, 22 * s)) return;
    svg('ellipse', { cx: x, cy: y + 6, rx: 26 * s, ry: 9 * s, fill: 'rgba(0,0,0,.18)' }, g);
    svg('rect', { x: x - 5 * s, y: y - 20 * s, width: 10 * s, height: 26 * s, fill: '#7a4b26', rx: 3 }, g);
    svg('polygon', { points: `${x - 30 * s},${y - 18 * s} ${x},${y - 78 * s} ${x + 30 * s},${y - 18 * s}`, fill: '#2f8a3c' }, g);
    svg('polygon', { points: `${x - 24 * s},${y - 42 * s} ${x},${y - 92 * s} ${x + 24 * s},${y - 42 * s}`, fill: '#3fa34a' }, g);
    svg('polygon', { points: `${x},${y - 92 * s} ${x + 24 * s},${y - 42 * s} ${x + 4 * s},${y - 46 * s}`, fill: '#58bb57' }, g);
  };
  const rock = (x, y, s) => {
    if (!isClear(x, y, 20 * s)) return;
    svg('polygon', { points: `${x - 22 * s},${y + 8 * s} ${x - 14 * s},${y - 14 * s} ${x + 6 * s},${y - 20 * s} ${x + 22 * s},${y - 4 * s} ${x + 18 * s},${y + 10 * s}`, fill: '#7d8794' }, g);
    svg('polygon', { points: `${x - 14 * s},${y - 14 * s} ${x + 6 * s},${y - 20 * s} ${x + 2 * s},${y - 2 * s}`, fill: '#a3adb8' }, g);
  };
  const lily = (x, y, s) => {
    if (!isClear(x, y, 16 * s)) return;
    const a = rnd() * 360;
    svg('path', { d: `M${x} ${y}m${18 * s} 0a${18 * s} ${13 * s} 0 1 1 -6 -9l-12 9z`, fill: '#4daa48', transform: `rotate(${a} ${x} ${y})`, stroke: '#2f7d33', 'stroke-width': 1.5 }, g);
    if (rnd() < 0.45) {
      for (let i = 0; i < 6; i++) svg('ellipse', { cx: x, cy: y - 7 * s, rx: 3.5 * s, ry: 8 * s, fill: i % 2 ? '#ff9cc4' : '#ffc2db', transform: `rotate(${i * 60} ${x} ${y - 1 * s})` }, g);
      svg('circle', { cx: x, cy: y - 1 * s, r: 3.5 * s, fill: '#ffd84a' }, g);
    }
  };
  const reeds = (x, y, s) => {
    if (!isClear(x, y, 14 * s)) return;
    for (let i = -1; i <= 1; i++) {
      svg('path', { d: `M${x + i * 7 * s} ${y}q${i * 4 * s} ${-30 * s} ${i * 2 * s} ${-55 * s}`, stroke: '#4f9a3a', 'stroke-width': 4 * s, fill: 'none', 'stroke-linecap': 'round' }, g);
      svg('rect', { x: x + i * 7 * s + i * 2 * s - 3.5 * s, y: y - 62 * s + Math.abs(i) * 8 * s, width: 7 * s, height: 18 * s, rx: 3.5 * s, fill: '#8a5a2b' }, g);
    }
  };
  // kıyı ağaçları
  [[-40, 60, 1.1], [40, -20, 0.9], [130, -40, 1], [240, -45, .85], [-50, 300, 1], [-55, 820, 1.1], [30, 1000, .9], [190, 1040, .8], [1250, -40, .9], [1380, -40, 1], [1520, -20, 1.1], [1640, 40, 1], [1650, 960, 1.1], [1610, 1050, .8], [700, 1050, .9], [900, 1040, 1], [1040, 1050, .8]].forEach((t) => tree(t[0], t[1], t[2]));
  [[-20, 160, 1], [330, -30, .9], [1450, -40, .8], [1665, 880, 1], [800, 1030, .9], [-20, 960, 1]].forEach((r) => rock(r[0], r[1], r[2]));
  // iç adacıklar ve küçük ahşap köprü
  const island = (x, y, rx, ry) => {
    svg('ellipse', { cx: x, cy: y + 8, rx, ry, fill: '#3f8f3a' }, g);
    svg('ellipse', { cx: x, cy: y, rx, ry, fill: '#62b44c' }, g);
  };
  island(790, 470, 70, 46); island(785, 740, 62, 40); island(1215, 520, 46, 34);
  const fb = svg('g', null, g);
  svg('rect', { x: 772, y: 505, width: 26, height: 200, fill: '#8a5a2b', rx: 4 }, fb);
  for (let y = 512; y < 700; y += 13) svg('rect', { x: 768, y, width: 34, height: 8, fill: '#c99158', rx: 2 }, fb);
  tree(805, 470, .75); rock(765, 735, .8); tree(1220, 520, .6); reeds(820, 745, .8);
  // nilüferler, sazlıklar, taşlar (bağlantıları kapatmadan)
  for (let i = 0; i < 110; i++) {
    const x = FULL_VIEW.x + 30 + rnd() * (FULL_VIEW.w - 60), y = FULL_VIEW.y + 30 + rnd() * (FULL_VIEW.h - 60);
    const k = rnd();
    if (k < 0.62) lily(x, y, 0.8 + rnd() * 0.5); else if (k < 0.8) reeds(x, y, 0.7 + rnd() * 0.4); else rock(x, y, 0.6 + rnd() * 0.5);
  }
}

function drawTile(n) {
  const g = svg('g', { class: 'tile', transform: `translate(${n.x},${n.y})`, 'data-id': n.id }, layers.tiles);
  svg('title', null, g).textContent = tileName(n);
  let [face, side] = TILE_STYLE[n.type] || TILE_STYLE.normal;
  if (n.type === 'normal' && n.arm) [face, side] = ARM_TINT[n.arm];
  let w = 70, h = 60;
  if (n.type === 'start' || n.type === 'finish') { w = 130; h = 110; }
  if (n.branch) { w = 86; h = 72; }
  if (n.arm) {
    svg('rect', { class: 'arm-glow', 'data-arm': n.arm, 'data-of': n.arm_of, x: -w / 2 - 7, y: -h / 2 - 7, width: w + 14, height: h + 20, rx: 22, stroke: ARM_COLOR[n.arm] }, g);
  }
  svg('ellipse', { cx: 0, cy: h / 2 + 6, rx: w / 2 + 4, ry: 10, fill: 'rgba(0,40,40,.28)' }, g);
  svg('rect', { x: -w / 2, y: -h / 2 + 8, width: w, height: h, rx: 15, fill: side }, g);
  svg('rect', { class: 'tile-face', x: -w / 2, y: -h / 2, width: w, height: h, rx: 15, fill: face }, g);
  svg('rect', { x: -w / 2 + 6, y: -h / 2 + 4, width: w - 12, height: 8, rx: 4, fill: 'rgba(255,255,255,.35)' }, g);
  if (n.arm && n.type !== 'normal') svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 15, fill: 'none', stroke: ARM_COLOR[n.arm], 'stroke-width': 4 }, g);
  if (ICON_OF[n.type]) svg('use', { href: '#' + ICON_OF[n.type], x: -21, y: -23, width: 42, height: 42 }, g);
  if (n.type === 'finish') {
    svg('use', { href: '#ic-flag', x: 20, y: -104, width: 56, height: 56 }, g);
    svg('use', { href: '#ic-flag', x: -76, y: -104, width: 56, height: 56 }, g);
  }
}

function tileName(n) {
  const names = { start: 'Başlangıç', finish: 'Bitiş', normal: 'Taş kare' };
  const l = LEGEND.find((x) => x[0] === n.type);
  return l ? l[1] : names[n.type] || n.type;
}

function drawSigns() {
  const g = layers.signs;
  const sign = (x, y, text, fill, w) => {
    svg('rect', { x: x - 4, y: y, width: 8, height: 46, fill: '#6b4320' }, g);
    svg('rect', { x: x - w / 2, y: y - 30, width: w, height: 36, rx: 10, fill: fill, stroke: '#3c250f', 'stroke-width': 3 }, g);
    const t = svg('text', { x, y: y - 6, 'text-anchor': 'middle', 'font-size': 20, 'font-weight': 900, fill: '#fff', 'font-family': 'ui-rounded, system-ui, sans-serif' }, g);
    t.textContent = text;
  };
  const s = node(BOARD.start), f = node(BOARD.finish);
  sign(s.x, s.y + 92, 'BAŞLANGIÇ', '#8a5a2b', 150);
  sign(f.x - 115, f.y + 20, 'BİTİŞ', '#c0392b', 100);
  for (const n of Object.values(BOARD.nodes)) {
    if (!n.branch) continue;
    const L = node(n.branch.left), R = node(n.branch.right);
    const tag = (a, label, color) => {
      const x = (n.x + a.x) / 2 + (a.x - n.x) * 0.15, y = (n.y + a.y) / 2 - 2;
      svg('rect', { x: x - 30, y: y - 15, width: 60, height: 30, rx: 15, fill: color, stroke: '#fff', 'stroke-width': 2.5 }, g);
      const t = svg('text', { x, y: y + 6, 'text-anchor': 'middle', 'font-size': 18, 'font-weight': 900, fill: '#fff', 'font-family': 'ui-rounded, system-ui, sans-serif' }, g);
      t.textContent = label;
    };
    tag(L, 'SOL', ARM_COLOR.left);
    tag(R, 'SAĞ', ARM_COLOR.right);
  }
}

/* ================================================================ karakterler */
function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  let r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  if (f < 0) { r *= 1 + f; g *= 1 + f; b *= 1 + f; } else { r += (255 - r) * f; g += (255 - g) * f; b += (255 - b) * f; }
  return '#' + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');
}

function makeChar(parent, color, captain, num) {
  const outer = svg('g', null, parent);
  const flip = svg('g', null, outer);
  const body = svg('g', { class: 'char-body' }, flip);
  const dark = shade(color, -0.35), light = shade(color, 0.35);
  if (captain) {
    svg('line', { x1: 15, y1: -14, x2: 15, y2: -66, stroke: '#6b4320', 'stroke-width': 3, 'stroke-linecap': 'round' }, body);
    svg('path', { d: 'M16 -66h22l-6 8 6 8h-22z', fill: color, stroke: dark, 'stroke-width': 1.5 }, body);
    const t = svg('text', { x: 25, y: -53.5, 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 900, fill: '#fff', 'font-family': 'ui-rounded, system-ui, sans-serif' }, body);
    t.textContent = num;
  }
  svg('ellipse', { cx: -6, cy: -2, rx: 6, ry: 4, fill: dark }, body);
  svg('ellipse', { cx: 6, cy: -2, rx: 6, ry: 4, fill: dark }, body);
  svg('ellipse', { cx: 0, cy: -20, rx: 16, ry: 19, fill: color }, body);
  svg('ellipse', { cx: 0, cy: -24, rx: 11.5, ry: 10.5, fill: '#fff6e6' }, body);
  svg('ellipse', { cx: -4.5, cy: -25.5, rx: 2.2, ry: 2.8, fill: '#1f1f2b' }, body);
  svg('ellipse', { cx: 4.5, cy: -25.5, rx: 2.2, ry: 2.8, fill: '#1f1f2b' }, body);
  svg('circle', { cx: -3.8, cy: -26.6, r: 0.8, fill: '#fff' }, body);
  svg('circle', { cx: 5.2, cy: -26.6, r: 0.8, fill: '#fff' }, body);
  svg('ellipse', { cx: -8, cy: -20.5, rx: 2.6, ry: 1.5, fill: '#ffb3b3' }, body);
  svg('ellipse', { cx: 8, cy: -20.5, rx: 2.6, ry: 1.5, fill: '#ffb3b3' }, body);
  svg('path', { d: 'M-3 -20.5q3 3 6 0', fill: 'none', stroke: '#1f1f2b', 'stroke-width': 1.4, 'stroke-linecap': 'round' }, body);
  svg('path', { d: 'M-15 -12q15 9 30 0l-2 5q-13 6-26 0z', fill: light }, body);
  svg('ellipse', { cx: 0, cy: -35, rx: 19, ry: 4.5, fill: dark }, body);
  svg('path', { d: 'M-12 -35q0-14 12-14t12 14z', fill: dark }, body);
  svg('rect', { x: -12, y: -39, width: 24, height: 3.5, fill: light }, body);
  return { outer, flip, body };
}

let tokens = {};          // teamId -> {g, shadowG, chars:[{...}], ring}
let disp = {};            // teamId -> {node, anim, face}
let lastAnimSeq = 0;
let lastDiceSeq = 0;
let boardReady = false;

function resetBoardRuntime() {
  if (layers.tokens) { layers.tokens.innerHTML = ''; layers.shadows.innerHTML = ''; }
  tokens = {}; disp = {}; lastAnimSeq = 0; lastDiceSeq = 0; boardReady = false;
}

const FORMATION4 = [[4, 10], [-25, -2], [27, 0], [-17, 18]];   // kaptan + 3 küçük
const MAX_CHARS = 9;           // tahtada en fazla kaptan + 8 küçük karakter
function formation(i, n) {
  if (n <= 4) return FORMATION4[i];
  if (i === 0) return [4, 12];
  const m = Math.min(n, MAX_CHARS) - 1, k = i - 1;
  const a = Math.PI * (1.05 + 0.9 * (k + 0.5) / m);
  return [4 + Math.cos(a) * 36, 6 + Math.sin(a) * 22];
}

function buildTokens(s) {
  layers.tokens.innerHTML = ''; layers.shadows.innerHTML = '';
  tokens = {};
  for (const t of s.teams) {
    const g = svg('g', { class: 'team', 'data-team': t.id }, layers.tokens);
    const sg = svg('g', null, layers.shadows);
    const ring = svg('ellipse', { class: 'active-ring', rx: 30, ry: 11, fill: 'none', stroke: '#ffe066', 'stroke-width': 4 }, sg);
    const chars = [];
    for (let i = 0; i < Math.min(t.size, MAX_CHARS); i++) {
      const captain = i === 0;
      const sh = svg('ellipse', { rx: captain ? 17 : 11, ry: captain ? 6 : 4, fill: 'rgba(0,30,30,.35)' }, sg);
      const c = makeChar(g, t.color, captain, t.num);
      chars.push(Object.assign(c, { shadow: sh, scale: captain ? 1.2 : (t.size > 4 ? 0.6 : 0.72), lastK: -1, x: 0, y: 0, f0: formation(i, t.size) }));
    }
    // kaptan en önde çizilsin
    g.appendChild(chars[0].outer);
    tokens[t.id] = { g, sg, ring, chars };
  }
}

function syncTokens(prev, s) {
  const fresh = !boardReady || !prev || !prev.teams.length || Object.keys(tokens).length !== s.teams.length;
  if (fresh) {
    buildTokens(s);
    disp = {};
    for (const t of s.teams) disp[t.id] = { node: t.pos, anim: null, face: 1 };
    // Geç bağlanan cihaz eski animasyonu oynatmaz: doğrudan mevcut kareye.
    lastAnimSeq = s.anim ? s.anim.seq : 0;
    lastDiceSeq = s.dice ? s.dice.seq : 0;
    showDie(s.dice && s.dice.value, false);
    boardReady = true;
  } else {
    if (s.dice && s.dice.seq > lastDiceSeq) { lastDiceSeq = s.dice.seq; spinDie(s.dice); }
    if (s.anim && s.anim.seq > lastAnimSeq) {
      lastAnimSeq = s.anim.seq;
      const d = disp[s.anim.team];
      if (d) { d.anim = Object.assign({}, s.anim); d.node = s.anim.from; for (const c of tokens[s.anim.team].chars) c.lastK = -1; }
    }
  }
  for (const t of s.teams) if (!disp[t.id].anim) disp[t.id].node = t.pos;
  updateArmGlow();
}

const ease = (f) => (f < 0.5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2);

function slotOffsets(n, isStart) {
  if (n <= 1) return [[0, 0]];
  const out = [];
  const cols = isStart ? Math.min(n, 3) : Math.min(n, 2);
  const sx = isStart ? 52 : 34, sy = isStart ? 40 : 26;
  const rows = Math.ceil(n / cols);
  for (let i = 0; i < n; i++) {
    const r = Math.floor(i / cols), c = i % cols;
    const inRow = Math.min(cols, n - r * cols);
    out.push([(c - (inRow - 1) / 2) * sx, (r - (rows - 1) / 2) * sy]);
  }
  return out;
}

function frame() {
  requestAnimationFrame(frame);
  if (!boardReady || !state || !state.teams.length) return;
  const now = serverNow();
  const groups = {};
  for (const t of state.teams) { const d = disp[t.id]; if (d && !d.anim) (groups[d.node] = groups[d.node] || []).push(t.id); }
  const order = [];
  for (const t of state.teams) {
    const d = disp[t.id], tok = tokens[t.id];
    if (!d || !tok) continue;
    let crowd = 1, slot = [0, 0];
    if (!d.anim) {
      const grp = groups[d.node];
      const idx = grp.indexOf(t.id);
      crowd = grp.length;
      slot = slotOffsets(crowd, d.node === BOARD.start || d.node === BOARD.finish)[idx];
    }
    const atEnds = !d.anim && (d.node === BOARD.start || d.node === BOARD.finish);
    const fs = crowd > 1 ? (atEnds ? Math.max(0.6, 0.85 - crowd * 0.03) : 0.62) : 1;           // kalabalık karede dizilim küçülür
    let capY = 0, capX = 0;
    if (d.anim) {
      const a = d.anim;
      let done = true;
      tok.chars.forEach((c, i) => {
        const tau = now - a.start_at - i * FOLLOW_DELAY;
        let p, hgt = 0;
        if (tau <= 0) { p = node(a.from); done = false; }
        else {
          const k = Math.floor(tau / a.step_ms);
          if (k >= a.path.length) { p = node(a.path[a.path.length - 1]); if (c.lastK !== a.path.length) { land(c, i, p, t); c.lastK = a.path.length; } }
          else {
            done = false;
            const f = (tau - k * a.step_ms) / a.step_ms;
            const p0 = k === 0 ? node(a.from) : node(a.path[k - 1]), p1 = node(a.path[k]);
            if (c.lastK !== k) { if (k > 0) land(c, i, p0, t); c.lastK = k; if (i === 0) d.face = p1.x < p0.x - 2 ? -1 : (p1.x > p0.x + 2 ? 1 : d.face); }
            const e = ease(f);
            p = { x: p0.x + (p1.x - p0.x) * e, y: p0.y + (p1.y - p0.y) * e };
            hgt = Math.sin(Math.PI * f) * JUMP_H * (a.kind === 'bridge' ? 2 : 1);
          }
        }
        placeChar(c, p.x + c.f0[0], p.y + c.f0[1], hgt, d.face, 1);
        if (i === 0) { capX = p.x + c.f0[0]; capY = p.y + c.f0[1]; }
      });
      if (done) {
        d.node = a.path[a.path.length - 1];
        d.anim = null;
        const st = state.teams.find((x) => x.id === t.id);
        if (st && st.pos !== d.node && !(state.anim && state.anim.team === t.id && state.anim.seq > a.seq)) d.node = st.pos;
        renderOverlays();
      }
    } else {
      const p = node(d.node);
      tok.chars.forEach((c, i) => {
        placeChar(c, p.x + slot[0] + c.f0[0] * fs, p.y + slot[1] + c.f0[1] * fs, 0, d.face, fs);
      });
      const f0 = tok.chars[0].f0;
      capX = p.x + slot[0] + f0[0] * fs; capY = p.y + slot[1] + f0[1] * fs;
    }
    const active = state.turn.team === t.id && !['finished', 'draw', 'captain_vote'].includes(state.phase);
    tok.ring.setAttribute('cx', capX); tok.ring.setAttribute('cy', capY);
    tok.ring.style.display = active ? '' : 'none';
    tok.ring.setAttribute('stroke', active ? '#ffe066' : 'none');
    order.push([capY + (active ? 1000 : 0), tok.g]);
  }
  order.sort((a, b) => a[0] - b[0]);
  const kids = layers.tokens.childNodes;
  order.forEach((o, i) => { if (kids[i] !== o[1]) layers.tokens.appendChild(o[1]); });
}

function placeChar(c, x, y, hgt, face, fs) {
  const s = c.scale * fs;
  if (c.x !== x || c.y !== y || c.h !== hgt || c.f !== face || c.s !== s) {
    c.outer.setAttribute('transform', `translate(${x.toFixed(1)},${(y - hgt).toFixed(1)}) scale(${s})`);
    c.flip.setAttribute('transform', face < 0 ? 'scale(-1,1)' : '');
    c.shadow.setAttribute('cx', x.toFixed(1)); c.shadow.setAttribute('cy', (y + 1).toFixed(1));
    const k = 1 - Math.min(0.45, hgt / 90);
    c.shadow.setAttribute('transform', `translate(${x},${y + 1}) scale(${k * fs}) translate(${-x},${-y - 1})`);
    c.x = x; c.y = y; c.h = hgt; c.f = face; c.s = s;
  }
}

function land(c, i, p, team) {
  if (c.body.animate) c.body.animate([{ transform: 'scale(1.18,0.8)' }, { transform: 'scale(0.95,1.06)' }, { transform: 'scale(1,1)' }], { duration: 170, easing: 'ease-out' });
  if (i === 0) {
    const ring = svg('ellipse', { class: 'splash', cx: p.x + c.f0[0], cy: p.y + c.f0[1] + 2, rx: 14, ry: 5, fill: 'none', stroke: '#e9fbff', 'stroke-width': 3 }, layers.fx);
    if (ring.animate) {
      const an = ring.animate([{ transform: 'scale(.6)', opacity: 0.9 }, { transform: 'scale(2.2)', opacity: 0 }], { duration: 380, easing: 'ease-out' });
      ring.style.transformBox = 'fill-box'; ring.style.transformOrigin = 'center';
      an.onfinish = () => ring.remove();
    } else setTimeout(() => ring.remove(), 400);
  }
}

function updateArmGlow() {
  const root = $('#board');
  const ch = state && state.phase === 'choice' && state.choice;
  root.classList.toggle('choosing', !!ch);
  root.querySelectorAll('.arm-glow').forEach((e) => {
    e.style.display = ch && String(ch.node) === e.getAttribute('data-of') ? '' : 'none';
  });
}

/* ================================================================ yakınlaştırma / sürükleme */
function setView(v) {
  const minW = 380;
  v.w = Math.max(minW, Math.min(FULL_VIEW.w * 1.05, v.w));
  v.h = v.w * FULL_VIEW.h / FULL_VIEW.w;
  v.x = Math.max(FULL_VIEW.x - v.w * 0.3, Math.min(FULL_VIEW.x + FULL_VIEW.w - v.w * 0.7, v.x));
  v.y = Math.max(FULL_VIEW.y - v.h * 0.3, Math.min(FULL_VIEW.y + FULL_VIEW.h - v.h * 0.7, v.y));
  view = v;
  $('#board').setAttribute('viewBox', `${v.x} ${v.y} ${v.w} ${v.h}`);
}
function zoomAt(factor, cx, cy) {
  const nw = view.w * factor, nh = nw * FULL_VIEW.h / FULL_VIEW.w;
  setView({ x: cx - (cx - view.x) * (nw / view.w), y: cy - (cy - view.y) * (nh / view.h), w: nw, h: nh });
}
function clientToWorld(cx, cy) {
  const r = $('#board').getBoundingClientRect();
  const sc = Math.max(view.w / r.width, view.h / r.height);
  const ox = (r.width - view.w / sc) / 2, oy = (r.height - view.h / sc) / 2;
  return { x: view.x + (cx - r.left - ox) * sc, y: view.y + (cy - r.top - oy) * sc, sc };
}
function setupPanZoom() {
  const el = $('#board');
  const ptrs = new Map();
  let last = null;
  el.addEventListener('pointerdown', (e) => { el.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY }); last = null; });
  el.addEventListener('pointermove', (e) => {
    if (!ptrs.has(e.pointerId)) return;
    ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const ps = [...ptrs.values()];
    if (ps.length === 1) {
      const p = ps[0];
      if (last && last.n === 1) {
        const { sc } = clientToWorld(p.x, p.y);
        setView({ x: view.x - (p.x - last.x) * sc, y: view.y - (p.y - last.y) * sc, w: view.w, h: view.h });
      }
      last = { n: 1, x: p.x, y: p.y };
    } else if (ps.length >= 2) {
      const [a, b] = ps;
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dist = Math.hypot(a.x - b.x, a.y - b.y);
      if (last && last.n === 2) {
        const w = clientToWorld(mx, my);
        zoomAt(last.dist / dist, w.x, w.y);
        const { sc } = clientToWorld(mx, my);
        setView({ x: view.x - (mx - last.x) * sc, y: view.y - (my - last.y) * sc, w: view.w, h: view.h });
      }
      last = { n: 2, x: mx, y: my, dist };
    }
  });
  const up = (e) => { ptrs.delete(e.pointerId); last = null; };
  el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
  el.addEventListener('wheel', (e) => { e.preventDefault(); const w = clientToWorld(e.clientX, e.clientY); zoomAt(e.deltaY > 0 ? 1.12 : 1 / 1.12, w.x, w.y); }, { passive: false });
  $('#zoom-in').onclick = () => zoomAt(1 / 1.3, view.x + view.w / 2, view.y + view.h / 2);
  $('#zoom-out').onclick = () => zoomAt(1.3, view.x + view.w / 2, view.y + view.h / 2);
  $('#zoom-fit').onclick = () => setView(Object.assign({}, FIT_VIEW));
  document.addEventListener('gesturestart', (e) => e.preventDefault());
}

/* ================================================================ zar */
function showDie(v, landed) {
  const die = $('#die');
  const pips = { 1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] }[v] || [];
  die.innerHTML = Array.from({ length: 9 }, (_, i) => `<i class="${pips.includes(i) ? 'on' : ''}"></i>`).join('');
  die.setAttribute('aria-label', v ? `Zar: ${v}` : 'Zar');
  if (landed) { die.classList.remove('landed'); void die.offsetWidth; die.classList.add('landed'); }
}
let spinTimer = null;
function spinDie(d) {
  const die = $('#die');
  clearInterval(spinTimer);
  const end = d.at + DICE_SPIN_MS;
  if (serverNow() >= end) { showDie(d.value, true); return; }
  die.classList.add('rolling');
  spinTimer = setInterval(() => {
    if (serverNow() >= end) {
      clearInterval(spinTimer); die.classList.remove('rolling'); showDie(d.value, true); renderPanel();
    } else showDie(1 + Math.floor(Math.random() * 6), false);
  }, 80);
}
function diceSpinning() { return state && state.dice && state.dice.seq && serverNow() < state.dice.at + DICE_SPIN_MS; }

/* ================================================================ panel */
function teamById(id) { return state.teams.find((t) => t.id === id); }
function secsLeft(dl) { return dl ? Math.max(0, Math.ceil((dl - serverNow()) / 1000)) : 0; }

function stepsLeftNow() {
  const a = state.anim;
  if (state.phase === 'choice' && state.choice) return state.choice.remaining;
  if (a && disp[a.team] && disp[a.team].anim) {
    const k = Math.max(0, Math.floor((serverNow() - a.start_at) / a.step_ms));
    return Math.max(0, a.path.length - k) + (a.remaining_after || 0);
  }
  return null;
}

function renderPanel() {
  if (!state || state.phase === 'lobby' || !BOARD) return;
  const me = state.me, mine = me.team != null ? teamById(me.team) : null;
  if (mine) {
    $('#my-team').innerHTML = `
      <div class="team-head"><div class="team-badge" style="background:${mine.color}">${mine.num}</div>
        <div><div class="team-title">Takım ${mine.num} · ${esc(mine.name)}</div>
        <div class="team-sub">Kaptan: <b>${mine.captain ? esc(mine.captain) : 'oylamayla seçiliyor…'}</b></div></div></div>
      <div class="team-members">${mine.members.map((m, i) => { const cap = mine.captain && m === mine.captain; return `<span class="${cap ? 'cap' : ''} ${m === me.name ? 'me' : ''}">${cap ? '★ ' : ''}${esc(m)}</span>`; }).join('')}</div>
      <div class="badges">${me.is_captain ? '<span class="badge you">Kaptan sensin</span>' : ''}${mine.shield ? '<span class="badge shield">🛡 Kalkan var</span>' : ''}${mine.skip_next ? '<span class="badge skip">Sonraki tur atlanacak</span>' : ''}</div>`;
  } else $('#my-team').innerHTML = '<div class="muted">İzleyici</div>';

  const cur = state.turn.team != null ? teamById(state.turn.team) : null;
  $('#turn-line').innerHTML = cur ? `<span class="dot" style="background:${cur.color}"></span>Sıra: Takım ${cur.num} · ${esc(cur.name)}` : '';
  renderStatus();

  const order = state.teams.slice().sort((a, b) => a.rank - b.rank);
  $('#ranking').innerHTML = order.map((t) => `
    <li class="${t.id === state.turn.team ? 'active' : ''} ${t.id === me.team ? 'mine' : ''}">
      <span class="rk">${t.rank}</span><span class="dot" style="background:${t.color}"></span>
      <span class="nm">Takım ${t.num} · ${esc(t.name)} ${t.shield ? '🛡' : ''}${t.skip_next ? ' ⏸' : ''}</span>
      <span class="ds">${t.dist === 0 ? 'Bitişte' : 'bitişe ' + t.dist}</span></li>`).join('');

  const lc = state.last_card;
  if (lc) {
    const t = teamById(lc.team);
    const ic = { fwd2: 'ic-fwd', back2: 'ic-back', shield: 'ic-shield' }[lc.key];
    $('#last-card').classList.remove('muted');
    $('#last-card').innerHTML = `<svg viewBox="0 0 40 40"><use href="#${ic}"/></svg><div><b>${esc(lc.title)}</b>${esc(lc.text)}<br><span class="muted">Takım ${t.num} · ${esc(t.name)}</span></div>`;
  }
  $('#log').innerHTML = state.log.slice().reverse().map((l) => {
    const t = l.team != null ? teamById(l.team) : null;
    return `<li style="border-color:${t ? t.color : '#2d4577'}">${esc(l.text)}</li>`;
  }).join('');
}

function renderStatus() {
  if (!state || state.phase === 'lobby') return;
  const cur = state.turn.team != null ? teamById(state.turn.team) : null;
  const myTurn = cur && cur.id === state.me.team;
  let txt = '', banner = '';
  switch (state.phase) {
    case 'draw': txt = 'Takım kurası çekiliyor…'; banner = 'Takım kurası'; break;
    case 'captain_vote': txt = 'Takımlar kaptanını seçiyor'; banner = 'Kaptan oylaması'; break;
    case 'roll':
      txt = myTurn && state.me.is_captain ? `Zarı at! (${secsLeft(state.deadline)} sn)` : `Kaptan ${esc(cur.captain)} zar atacak · ${secsLeft(state.deadline)} sn`;
      banner = myTurn ? (state.me.is_captain ? 'Sıra sizde – zarı at!' : `Sıra sizde – kaptan ${esc(cur.captain)} zar atacak`) : `Takım ${cur.num} zar atıyor`;
      break;
    case 'moving': txt = state.anim && state.anim.dir === 'back' ? 'Takım geri gidiyor…' : 'Takım zıplayarak ilerliyor…'; banner = `Takım ${cur.num} hareket ediyor`; break;
    case 'choice': txt = `Kaptan rota seçiyor · ${secsLeft(state.deadline)} sn`; banner = myTurn ? 'Yol ayrımı! Kaptan sağı ya da solu seçsin' : `Takım ${cur.num} yol ayrımında`; break;
    case 'question': {
      const q = state.question;
      const qt = teamById(q.team);
      txt = `Takım ${qt.num} soruyu cevaplıyor · oy ${q.voted}/${q.total}`; banner = q.team === state.me.team ? 'Su sorusu – oyunu ver!' : `Takım ${qt.num} su sorusu çözüyor`; break;
    }
    case 'reveal': txt = state.reveal ? esc(state.reveal.title) : ''; banner = txt; break;
    case 'finished': { const w = teamById(state.winner); txt = 'Oyun bitti'; banner = `Takım ${w.num} kazandı!`; break; }
  }
  $('#status-line').innerHTML = txt;
  const b = $('#turn-banner');
  b.innerHTML = cur ? `<span class="dot" style="background:${cur.color}"></span>${banner}` : banner;
  b.classList.toggle('mine', !!(myTurn && ['roll', 'choice', 'question'].includes(state.phase)));
  const steps = stepsLeftNow();
  const pill = $('#steps-pill');
  if (steps != null && steps > 0) { pill.hidden = false; pill.textContent = `👣 ${steps} adım kaldı`; } else pill.hidden = true;
}

function canRoll() {
  return state && state.phase === 'roll' && state.me.is_captain && state.turn.team === state.me.team && !busy;
}
function renderControls() {
  if (state && state.phase === 'lobby') { renderTeamPicker(); return; }
  if (!state) return;
  const ok = canRoll();
  $('#roll-btn').disabled = !ok;
  $('#roll-float').hidden = !ok;
  const isCap = state.phase === 'choice' && state.choice && state.me.is_captain && state.choice.team === state.me.team;
  $('#go-left').disabled = !isCap || busy || diceSpinning();
  $('#go-right').disabled = !isCap || busy || diceSpinning();
}

function buildLegend() {
  $('#legend').innerHTML = LEGEND.map(([type, name, rule]) => {
    const [face, side] = TILE_STYLE[type];
    return `<li><svg viewBox="0 0 48 42"><rect x="2" y="8" width="44" height="32" rx="9" fill="${side}"/><rect x="2" y="2" width="44" height="32" rx="9" fill="${face}"/><use href="#${ICON_OF[type]}" x="9" y="3" width="30" height="30"/></svg><span><b>${name}:</b> ${rule}</span></li>`;
  }).join('');
}

/* ================================================================ katmanlar: rota, soru, kart, bitiş */
function teamAnimating(id) { return disp[id] && disp[id].anim; }

function renderOverlays() {
  if (!state || state.phase === 'lobby' || !boardReady) return;
  const me = state.me;
  // rota seçimi
  const rb = $('#route-bar');
  const ch = state.phase === 'choice' && state.choice && !teamAnimating(state.choice.team) ? state.choice : null;
  rb.hidden = !ch;
  if (ch) {
    const t = teamById(ch.team);
    $('#route-steps').textContent = `Yol ayrımı · ${ch.remaining} adım kaldı`;
    $('#left-sub').textContent = `${ch.options.left.len} adım · ${ch.options.left.risk}`;
    $('#right-sub').textContent = `${ch.options.right.len} adım · ${ch.options.right.risk}`;
    $('#route-note').textContent = me.is_captain && ch.team === me.team
      ? `Seçmezsen süre dolunca güvenli ${ch.safe === 'left' ? 'sol' : 'sağ'} yol seçilir.`
      : `Takım ${t.num} kaptanı ${t.captain} seçiyor. Seçmezse güvenli ${ch.safe === 'left' ? 'sol' : 'sağ'} yol seçilir.`;
  }
  updateArmGlow();

  // kart / etki sonucu
  const rv = $('#reveal');
  const r = state.phase === 'reveal' && state.reveal && !['question', 'captains'].includes(state.reveal.kind) ? state.reveal : null;
  if (r) {
    const t = r.team != null ? teamById(r.team) : null;
    const ic = {
      mud: 'ic-mud', current: 'ic-current', whirlpool: 'ic-whirlpool', broken_bridge: 'ic-bridge', ice: 'ic-ice',
      treasure: 'ic-treasure', shortcut: 'ic-shortcut', shielded: 'ic-shield', skip: 'ic-bridge', timeout: 'ic-clock',
      card: { fwd2: 'ic-fwd', back2: 'ic-back', shield: 'ic-shield' }[r.card] || 'ic-surprise',
    }[r.kind] || 'ic-surprise';
    const key = JSON.stringify([r.kind, r.title, r.until]);
    if (rv.dataset.key !== key) {
      rv.dataset.key = key;
      rv.style.borderColor = t ? t.color : '#8d63d6';
      rv.innerHTML = `${t ? `<div class="rv-team" style="color:${shade(t.color, -0.3)}">Takım ${t.num} · ${esc(t.name)}</div>` : ''}
        <svg viewBox="0 0 40 40"><use href="#${ic}"/></svg><h2>${esc(r.title)}</h2><p>${esc(r.text)}</p>`;
    }
    rv.hidden = false;
  } else { rv.hidden = true; rv.dataset.key = ''; }

  renderQuestion();
  renderFinish();
  renderControls();
}

function renderQuestion() {
  const box = $('#question');
  const q = state.question;
  const show = q && (state.phase === 'question' || (state.phase === 'reveal' && state.reveal && state.reveal.kind === 'question'));
  if (!show) { box.hidden = true; box.dataset.key = ''; return; }
  const t = teamById(q.team);
  const res = q.result;
  const key = JSON.stringify([q.text, q.voted, q.my_vote, q.can_vote, !!res]);
  box.hidden = false;
  if (box.dataset.key === key) { const tm = box.querySelector('.q-timer'); if (tm) tm.textContent = `${secsLeft(q.deadline)} sn`; return; }
  box.dataset.key = key;
  const letters = 'ABCD';
  const opts = q.options.map((o, i) => {
    let cls = '';
    if (res) { if (i === res.correct_option) cls = 'correct'; else if (i === res.answer) cls = 'wrong'; }
    else if (q.my_vote === i) cls = 'mine';
    const cnt = res ? `<span class="cnt">${res.counts[i]} oy</span>` : (q.my_vote === i ? '<span class="cnt">senin oyun</span>' : '');
    return `<button class="q-opt ${cls}" data-opt="${i}" ${q.can_vote && !res ? '' : 'disabled'}><span class="lt">${letters[i]}</span><span>${esc(o)}</span>${cnt}</button>`;
  }).join('');
  let foot;
  if (res) {
    foot = `<div class="q-result"><h3>${esc(res.verdict)}</h3><p><b>${esc(res.consequence)}</b></p>
      ${res.answer == null ? '<p>Takım cevabı: yok (oy yok ya da kaptanın oyu eşitliği bozmadı).</p>' : `<p>Takım cevabı: ${letters[res.answer]}</p>`}
      <p>${esc(res.explanation)}</p>
      ${res.source ? `<p>Kaynak: <a href="${esc(res.source)}" target="_blank" rel="noopener">${esc(res.source)}</a></p>` : ''}</div>`;
  } else {
    const isMember = q.team === state.me.team;
    foot = `<div class="q-foot"><span>Oylar: ${q.voted}/${q.total}</span><span>⏱ <span class="q-timer">${secsLeft(q.deadline)} sn</span></span></div>
      ${isMember ? (q.my_vote != null ? '<div class="q-watch">Oyun alındı. Takım arkadaşların bekleniyor…</div>' : '<div class="q-watch">Takımınla konuş, kendi oyunu ver. Eşitlikte kaptanın oyu belirler.</div>')
        : `<div class="q-watch">Takım ${t.num} cevaplıyor – sen izliyorsun.</div>`}`;
  }
  box.innerHTML = `<div class="q-card" style="border-color:${t.color}">
    <div class="q-top"><span class="q-topic">${esc(q.topic)}</span><span>Takım ${t.num} · ${esc(t.name)}</span>${q.pit ? '<span class="q-pit">Çukur sorusu: yanlışsa 3 geri</span>' : ''}</div>
    <div class="q-text">${esc(q.text)}</div><div class="q-opts">${opts}</div>${foot}</div>`;
  box.querySelectorAll('.q-opt').forEach((b) => { b.onclick = () => action('/api/vote', { option: Number(b.dataset.opt) }); });
}

function renderFinish() {
  const f = $('#finish');
  if (state.phase !== 'finished' || state.winner == null || teamAnimating(state.winner)) { f.hidden = true; f.dataset.key = ''; return; }
  const key = String(state.version);
  if (f.dataset.key === key) { f.hidden = false; return; }
  f.dataset.key = key;
  const w = teamById(state.winner);
  const order = state.teams.slice().sort((a, b) => a.rank - b.rank);
  f.innerHTML = `<div class="finish-card"><div class="logo small"><span class="l1">GÖLET</span><span class="l2">YARIŞI</span></div>
    <h1>🏆 Takım ${w.num} · ${esc(w.name)} kazandı!</h1>
    <div class="muted">Kaptan ${esc(w.captain)} · ${w.members.map(esc).join(', ')}</div>
    <ol>${order.map((t) => `<li><span class="rk">${t.rank}.</span><span class="dot" style="background:${t.color}"></span>Takım ${t.num} · ${esc(t.name)}<span class="ds">${t.dist === 0 ? 'Bitiş' : 'bitişe ' + t.dist + ' kare'}</span></li>`).join('')}</ol>
    <div class="finish-actions">${state.me.is_host ? '<button class="btn yellow" id="btn-again">Yeni oyun (aynı oda)</button>' : '<div class="muted">Oda sahibi yeni oyun başlatabilir.</div>'}
      <button class="btn ghost small" id="btn-close-finish">Haritaya bak</button></div></div>`;
  f.hidden = false;
  const again = $('#btn-again'); if (again) again.onclick = () => action('/api/lobby');
  $('#btn-close-finish').onclick = () => { f.hidden = true; };
}


/* ================================================================ takım kurası animasyonu */
let drawRun = null;   // {key, revealed, timer, el...}

function renderDraw() {
  const box = $('#draw');
  const d = state.draw;
  if (state.phase !== 'draw' || !d) {
    if (drawRun) { clearInterval(drawRun.timer); drawRun = null; }
    box.hidden = true; box.innerHTML = '';
    document.querySelectorAll('.draw-me, .fly').forEach((e) => e.remove());
    return;
  }
  const key = d.start_at + ':' + d.order.length;
  if (drawRun && drawRun.key === key) return;
  if (drawRun) clearInterval(drawRun.timer);
  box.hidden = false;
  const teams = state.teams;
  box.innerHTML = `<div class="draw-head"><h1>TAKIM KURASI</h1><p>${d.order.length} oyuncu · ${teams.length} takım · ${teams.map((t) => t.size).join('-')}</p></div>
    <div class="drum-wrap"><div class="drum spin" id="drum"><span id="drum-name">Kura başlıyor…</span><span class="drum-team" id="drum-team"></span></div></div>
    <div class="draw-teams">${teams.map((t) => `<div class="dt" id="dt-${t.id}" style="border-color:${t.color}">
      <div class="dt-head"><div class="team-badge" style="background:${t.color}">${t.num}</div>Takım ${t.num} · ${esc(t.name)}<span class="cnt" id="dtc-${t.id}">0/${t.size}</span></div>
      <ul id="dtl-${t.id}"></ul></div>`).join('')}</div>`;
  const names = d.order.map((o) => o.name);
  drawRun = { key, revealed: 0, shuffleAt: 0, timer: null, fresh: serverNow() < d.start_at + d.intro_ms + d.interval };
  const run = drawRun;
  run.timer = setInterval(() => drawTick(run, d, names), 45);
  drawTick(run, d, names);
}

function drawTick(run, d, names) {
  if (drawRun !== run) return;
  const now = serverNow();
  const t = now - d.start_at;
  const drum = $('#drum'), nm = $('#drum-name'), tm = $('#drum-team');
  if (!drum) return;
  const due = t < d.intro_ms ? 0 : Math.min(d.order.length, Math.floor((t - d.intro_ms) / d.interval) + 1);
  const catchUp = due - run.revealed > 2;          // geç bağlanan cihaz: geçmişi anında doldur
  while (run.revealed < due) {
    const i = run.revealed++;
    revealDrawn(d.order[i], !catchUp && run.revealed === due);
  }
  const sinceLast = t - (d.intro_ms + (run.revealed - 1) * d.interval);
  if (run.revealed >= d.order.length) {
    if (sinceLast > 500) {
      drum.classList.remove('spin'); drum.style.borderColor = '#ffc83a';
      nm.textContent = 'Kura tamamlandı!'; tm.textContent = 'Sırada kaptan oylaması';
      if (!run.doneFx) { run.doneFx = true; confetti(40); }
    }
  } else if (run.revealed === 0 || sinceLast > d.interval * 0.55) {
    drum.classList.add('spin'); drum.style.borderColor = '#fff'; tm.textContent = '';
    if (now - run.shuffleAt > 70) { run.shuffleAt = now; nm.textContent = names[Math.floor(Math.random() * names.length)]; }
  }
}

function revealDrawn(o, animate) {
  const team = teamById(o.team);
  const drum = $('#drum'), nm = $('#drum-name'), tm = $('#drum-team');
  const isMe = o.name === state.me.name;
  const list = $('#dtl-' + o.team);
  const li = document.createElement('li');
  li.textContent = o.name;
  if (isMe) { li.classList.add('me'); $('#dt-' + o.team).classList.add('mine'); }
  list.appendChild(li);
  $('#dtc-' + o.team).textContent = `${list.children.length}/${team.size}`;
  if (!animate) return;
  drum.classList.remove('spin'); drum.classList.remove('hit'); void drum.offsetWidth; drum.classList.add('hit');
  drum.style.borderColor = team.color;
  nm.textContent = o.name; tm.textContent = `→ Takım ${team.num} · ${team.name}`; tm.style.color = team.color;
  li.classList.add('pending');
  const from = drum.getBoundingClientRect(), to = li.getBoundingClientRect();
  const fly = document.createElement('div');
  fly.className = 'fly'; fly.textContent = o.name; fly.style.background = team.color;
  fly.style.left = (from.left + from.width / 2 - 60) + 'px'; fly.style.top = (from.top + from.height / 2 - 16) + 'px';
  document.body.appendChild(fly);
  const dx = to.left - (from.left + from.width / 2 - 60), dy = to.top - (from.top + from.height / 2 - 16);
  const done = () => { fly.remove(); li.classList.remove('pending'); const card = $('#dt-' + o.team); if (card) { card.classList.remove('pulse'); void card.offsetWidth; card.classList.add('pulse'); } };
  if (fly.animate) {
    const an = fly.animate([{ transform: 'translate(0,0) scale(1.3)' }, { transform: `translate(${dx * 0.5}px, ${dy * 0.5 - 60}px) scale(1.1)`, offset: 0.5 }, { transform: `translate(${dx}px, ${dy}px) scale(1)` }], { duration: 520, easing: 'ease-in-out' });
    an.onfinish = done;
  } else setTimeout(done, 520);
  if (isMe) {
    setTimeout(() => {
      document.querySelectorAll('.draw-me').forEach((e) => e.remove());
      const b = document.createElement('div');
      b.className = 'draw-me';
      b.innerHTML = `🎉 Senin takımın: <span style="background:${team.color};color:#fff;border-radius:12px;padding:2px 10px;text-shadow:0 1px 0 rgba(0,0,0,.3)">Takım ${team.num} · ${esc(team.name)}</span>`;
      document.body.appendChild(b);
      confetti(60, team.color);
    }, 450);
  }
}

function confetti(n, color) {
  const colors = [color || '#ffc83a', '#19b5a5', '#ef5a4c', '#ffffff', '#8e63d2'];
  for (let i = 0; i < n; i++) {
    const c = document.createElement('div');
    c.className = 'confetti';
    c.style.left = Math.random() * 100 + 'vw';
    c.style.background = colors[i % colors.length];
    c.style.animationDuration = (1.6 + Math.random() * 1.6) + 's';
    c.style.animationDelay = (Math.random() * 0.4) + 's';
    document.body.appendChild(c);
    setTimeout(() => c.remove(), 3800);
  }
}

/* ================================================================ kaptan oylaması ve kaptanlar */
function renderCaptain() {
  const box = $('#captain');
  const cv = state.captain_vote;
  const capReveal = state.phase === 'reveal' && state.reveal && state.reveal.kind === 'captains' ? state.reveal : null;
  if (state.phase !== 'draw') document.querySelectorAll('.draw-me').forEach((e) => e.remove());
  if (state.phase === 'captain_vote' && cv) {
    const mine = state.me.team != null ? teamById(state.me.team) : null;
    const key = JSON.stringify(['v', cv.mine && cv.mine.my_vote, cv.teams.map((t) => t.voted)]);
    box.hidden = false;
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    let body = '';
    if (cv.mine && mine) {
      const c = cv.mine;
      const voted = c.my_vote != null;
      body = `<p>Takım ${mine.num} · <b style="color:${mine.color}">${esc(mine.name)}</b> – takım arkadaşlarından birini kaptan olarak seç.</p>
        <p class="muted">Kaptan zarı atar ve yol ayrımında rotayı seçer. Kendine oy veremezsin. En çok oyu alan kaptan olur; eşitlikte kura çekilir.</p>
        <div class="cap-grid">${c.candidates.map((x) => `<button class="cand ${x.me ? 'me' : ''} ${c.my_vote === x.index ? 'picked' : ''}" data-i="${x.index}" ${x.me || voted ? 'disabled' : ''}>
          <span class="av" style="background:${mine.color}">${esc(x.name.charAt(0).toUpperCase())}</span>${esc(x.name)}${x.me ? '<small>(sen)</small>' : ''}${c.my_vote === x.index ? '<small>✔ oyun</small>' : ''}</button>`).join('')}</div>
        <p><b>${voted ? 'Oyun alındı! Takım arkadaşların bekleniyor…' : 'Bir arkadaşına dokun.'}</b></p>`;
    } else if (mine) {
      body = `<p>Takım ${mine.num} kaptanı: <b>${esc(mine.captain || '')}</b>. Diğer takımlar bekleniyor…</p>`;
    } else body = '<p>Takımlar kaptanını seçiyor…</p>';
    box.innerHTML = `<div class="cap-card"><div class="logo small"><span class="l1">GÖLET</span><span class="l2">YARIŞI</span></div>
      <h1>👑 Kaptan oylaması</h1>${body}
      <div class="cap-timer">⏱ <span id="cap-timer">${secsLeft(cv.deadline)}</span> sn</div>
      <div class="cap-progress">${cv.teams.map((t) => { const tt = teamById(t.team); return `<span style="border-color:${tt.color}">Takım ${tt.num}: ${t.done ? 'hazır' : `${t.voted}/${t.total} oy`}</span>`; }).join('')}</div></div>`;
    box.querySelectorAll('.cand:not([disabled])').forEach((b) => { b.onclick = () => action('/api/captain', { index: Number(b.dataset.i) }); });
    return;
  }
  if (capReveal) {
    const key = 'r' + capReveal.until;
    box.hidden = false;
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    const how = (c) => ({ oy: `${c.votes} oyla seçildi`, esitlik: `eşitlik vardı, kurayla seçildi`, kura: 'oy verilmedi, kurayla seçildi', tek: 'tek kişilik takım' }[c.method]);
    box.innerHTML = `<div class="cap-card" style="max-width:1000px"><h1>👑 Kaptanlar belli oldu!</h1>
      <div class="caps-grid">${capReveal.captains.map((c, i) => { const t = teamById(c.team); return `<div class="capres" style="background:${t.color};animation-delay:${i * 0.25}s">
        <div class="crown">👑</div><small>Takım ${t.num} · ${esc(t.name)}</small><b>${esc(c.captain)}</b><small>${how(c)}</small></div>`; }).join('')}</div>
      <div class="order-line">Oyun sırası: ${capReveal.order.map((n) => `Takım ${n}`).join(' → ')}</div></div>`;
    confetti(50);
    return;
  }
  box.hidden = true; box.dataset.key = '';
}

/* ================================================================ başlangıç */
function init() {
  const params = new URLSearchParams(location.search);
  if (params.get('code')) $('#join-code').value = params.get('code').toUpperCase();

  $('#form-create').onsubmit = async (e) => {
    e.preventDefault();
    try {
      const d = await api('/api/create', { name: $('#create-name').value });
      saveSession({ code: d.code, token: d.token });
      applyState(d.state); pollLoop();
    } catch (err) { toast(err.message); }
  };
  $('#form-join').onsubmit = async (e) => {
    e.preventDefault();
    try {
      const d = await api('/api/join', { code: $('#join-code').value.trim().toUpperCase(), name: $('#join-name').value });
      saveSession({ code: d.code, token: d.token });
      applyState(d.state); pollLoop();
    } catch (err) { toast(err.message); }
  };
  $('#join-code').addEventListener('input', (e) => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''); });
  $('#btn-start').onclick = () => action('/api/start', { team_count: state.team_count });
  $('#tp-minus').onclick = () => action('/api/teams', { team_count: state.team_count - 1 });
  $('#tp-plus').onclick = () => action('/api/teams', { team_count: state.team_count + 1 });
  document.querySelectorAll('.btn-leave').forEach((b) => { b.onclick = () => { if (confirm('Bu cihazı odadan çıkarmak istiyor musun? Oyuna geri dönemezsin.')) leave(); }; });
  $('#roll-btn').onclick = () => { if (canRoll()) action('/api/roll'); };
  $('#roll-float').onclick = () => { if (canRoll()) action('/api/roll'); };
  $('#go-left').onclick = () => action('/api/choose', { side: 'left' });
  $('#go-right').onclick = () => action('/api/choose', { side: 'right' });
  setupPanZoom();
  showDie(null);

  // süre göstergeleri
  setInterval(() => {
    if (!state || state.phase === 'lobby') return;
    if (state.phase === 'captain_vote' && state.captain_vote) { const ct = $('#cap-timer'); if (ct) ct.textContent = secsLeft(state.captain_vote.deadline); }
    if (!boardReady) return;
    renderStatus();
    if (state.phase === 'choice') { $('#route-timer').textContent = `⏱ ${secsLeft(state.deadline)} sn`; renderControls(); }
    if (state.phase === 'question') { const tm = document.querySelector('.q-timer'); if (tm) tm.textContent = `${secsLeft(state.question.deadline)} sn`; }
    if (state.phase === 'captain_vote' && state.captain_vote) { const ct = $('#cap-timer'); if (ct) ct.textContent = secsLeft(state.captain_vote.deadline); }
  }, 250);

  if (session) { showScreen('home'); pollLoop(); } else showScreen('home');
}

init();
