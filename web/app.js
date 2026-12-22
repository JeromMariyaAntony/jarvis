// JARVIS web UI: always-on voice, spoken replies, and a live link to the desktop agent.
// Voice runs in the browser (Web Speech API). Commands go to the local agent over a
// WebSocket, or, when no agent is connected, to Claude directly in "browser mode".

const $ = (sel) => document.querySelector(sel);
const body = document.body;

// ------------------------------------------------------------------ settings
const SERVED_BY_AGENT = location.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(location.hostname);
const IS_MOBILE = matchMedia('(pointer: coarse)').matches;
const DEFAULTS = {
  agentUrl: SERVED_BY_AGENT ? `ws://${location.host}/ws` : 'ws://localhost:8765/ws',
  token: '',
  apiKey: '',
  voiceURI: '',
  rate: 1,
  lang: '',
  wake: !IS_MOBILE, // phones: tap the orb to talk (always-on listening drains battery and beeps on Android)
  wakeWord: 'jarvis',
  speak: true,
  stayActive: true, // once awake, treat everything said as a command until the user says "stop"
  speed: 'balanced',
  speedChosen: false,
  booted: false,
};

const store = {
  load() {
    try {
      const s = { ...DEFAULTS, ...JSON.parse(localStorage.getItem('jarvis.settings') || '{}') };
      if (s.rate === 1.05) s.rate = 1; // old default: natural voices sound best at normal speed
      if (!s.speedChosen) s.speed = 'balanced'; // full intelligence unless the user picked another speed
      return s;
    }
    catch { return { ...DEFAULTS }; }
  },
  save(s) { try { localStorage.setItem('jarvis.settings', JSON.stringify(s)); } catch { /* private mode */ } },
};

let settings = store.load();
if (SERVED_BY_AGENT) settings.agentUrl = DEFAULTS.agentUrl; // always use the agent that served this page

// The agent opens this page as .../#pair=CODE&autostart=1 (phones: ...&agent=wss://...).
// Remember the pairing and clean the URL so the code doesn't linger in history.
const LAUNCH = (() => {
  const p = new URLSearchParams(location.hash.slice(1));
  const out = { autostart: p.get('autostart') === '1' };
  const pair = p.get('pair');
  if (pair && /^[A-Za-z0-9_-]+$/.test(pair)) settings.token = pair;
  const agent = p.get('agent');
  if (agent && /^wss?:\/\/[^\s]+$/i.test(agent) && !SERVED_BY_AGENT) settings.agentUrl = agent;
  if (pair || agent) {
    store.save(settings);
    history.replaceState(null, '', location.pathname + location.search);
  }
  return out;
})();

// ------------------------------------------------------------------ app state
const app = {
  busy: false,
  phase: 'thinking', // thinking | acting while busy
  speaking: false,
  awaiting: false, // listening for a command without the wake word
  errorUntil: 0,
  followUp: false,
  replyEl: null,
  replyText: '',
  progress: '',
  screen: null, // { w, h }
  brain: null,
  link: null,
};

// ------------------------------------------------------------------ orb
class Orb {
  constructor(canvas) {
    this.c = canvas;
    this.ctx = canvas.getContext('2d');
    this.state = 'idle';
    this.level = 0;
    this.energy = 0.15;
    this.kickV = 0;
    this.t = 0;
    this.reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
    const loop = (ts) => { this.draw(ts); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  }
  resize() {
    const r = this.c.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.c.width = Math.max(1, Math.round(r.width * dpr));
    this.c.height = Math.max(1, Math.round(r.height * dpr));
  }
  kick() { this.kickV = Math.min(1, this.kickV + 0.45); }
  color() {
    return { idle: [63, 210, 255], listening: [63, 210, 255], thinking: [95, 184, 255], acting: [255, 181, 71],
      speaking: [143, 230, 255], error: [255, 93, 108] }[this.state] || [63, 210, 255];
  }
  draw(ts) {
    const { ctx, c } = this;
    const w = c.width, h = c.height, cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 * 0.92;
    const dt = this.reduced ? 0 : 1 / 60;
    this.t += dt;
    const base = { idle: 0.12, listening: 0.35, thinking: 0.5, acting: 0.62, speaking: 0.38, error: 0.5 }[this.state] ?? 0.15;
    const speakWobble = this.state === 'speaking' ? 0.25 * Math.abs(Math.sin(this.t * 9)) * (0.6 + 0.4 * Math.sin(this.t * 2.3)) : 0;
    const target = base + this.level * 0.9 + this.kickV * 0.4 + speakWobble;
    this.energy += (target - this.energy) * 0.12;
    this.kickV *= 0.9;
    const e = this.energy;
    const [r, g, b] = this.color();
    const col = (a) => `rgba(${r},${g},${b},${a})`;
    ctx.clearRect(0, 0, w, h);

    // core glow
    const coreR = R * (0.3 + e * 0.12);
    const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR * 2.2);
    grad.addColorStop(0, col(0.95));
    grad.addColorStop(0.25, col(0.55));
    grad.addColorStop(0.6, col(0.12));
    grad.addColorStop(1, col(0));
    ctx.fillStyle = grad;
    ctx.beginPath(); ctx.arc(cx, cy, coreR * 2.2, 0, Math.PI * 2); ctx.fill();

    ctx.lineCap = 'round';
    // outer hairline
    ctx.strokeStyle = col(0.18); ctx.lineWidth = Math.max(1, R * 0.006);
    ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.stroke();

    // tick ring
    const ticks = 96;
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2 + this.t * 0.05;
      const n = Math.sin(i * 0.7 + this.t * 3) * 0.5 + 0.5;
      const len = R * (0.025 + (i % 4 === 0 ? 0.035 : 0) + e * 0.05 * n);
      const r1 = R * 0.9, r2 = r1 - len;
      ctx.strokeStyle = col(0.25 + 0.5 * n * e);
      ctx.lineWidth = Math.max(1, R * (i % 4 === 0 ? 0.008 : 0.005));
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1);
      ctx.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2);
      ctx.stroke();
    }

    // rotating arc segments
    const spin = { idle: 0.25, listening: 0.6, thinking: 1.6, acting: 2.2, speaking: 0.8, error: 0.3 }[this.state] ?? 0.4;
    const arcs = [[0.76, 0.9, 1], [0.76, 0.5, 1], [0.66, 1.4, -1], [0.66, 0.35, -1], [0.56, 0.7, 1.4]];
    arcs.forEach(([rad, span, dir], i) => {
      const start = this.t * spin * dir + i * 2.1;
      ctx.strokeStyle = col(0.45 + e * 0.45);
      ctx.lineWidth = R * (0.018 + (i === 4 ? 0.006 : 0));
      ctx.beginPath(); ctx.arc(cx, cy, R * rad, start, start + span); ctx.stroke();
    });

    // inner wave ring (reacts to voice)
    const waveR = R * 0.45;
    ctx.strokeStyle = col(0.75);
    ctx.lineWidth = Math.max(1.5, R * 0.01);
    ctx.beginPath();
    const pts = 120;
    for (let i = 0; i <= pts; i++) {
      const a = (i / pts) * Math.PI * 2;
      const amp = R * 0.05 * (this.level * 1.4 + speakWobble + this.kickV * 0.6);
      const rr = waveR + Math.sin(a * 6 + this.t * 7) * amp + Math.sin(a * 11 - this.t * 5) * amp * 0.5;
      const x = cx + Math.cos(a) * rr, y = cy + Math.sin(a) * rr;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();

    // orbiting dots while thinking / acting
    if (this.state === 'thinking' || this.state === 'acting') {
      for (let i = 0; i < 3; i++) {
        const a = this.t * (2.4 + i * 0.5) + i * 2.09;
        const x = cx + Math.cos(a) * R * 0.84, y = cy + Math.sin(a) * R * 0.84;
        ctx.fillStyle = col(0.95);
        ctx.beginPath(); ctx.arc(x, y, R * 0.018, 0, Math.PI * 2); ctx.fill();
      }
    }
  }
}

// ------------------------------------------------------------------ sound
let audioCtx = null;
function chime(freq = 880, dur = 0.09, gain = 0.06) {
  try {
    audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = 'sine'; o.frequency.value = freq;
    g.gain.setValueAtTime(gain, audioCtx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + dur);
    o.connect(g).connect(audioCtx.destination);
    o.start(); o.stop(audioCtx.currentTime + dur);
  } catch { /* audio unavailable */ }
}

// ------------------------------------------------------------------ mic level (orb animation only)
class MicMeter {
  async start() {
    // On phones a second microphone capture can starve speech recognition; skip the meter there.
    if (IS_MOBILE || this.stream || !navigator.mediaDevices?.getUserMedia) return;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
      const src = audioCtx.createMediaStreamSource(this.stream);
      this.analyser = audioCtx.createAnalyser();
      this.analyser.fftSize = 512;
      this.data = new Uint8Array(this.analyser.fftSize);
      src.connect(this.analyser);
    } catch { this.stream = null; }
  }
  stop() { this.stream?.getTracks().forEach((t) => t.stop()); this.stream = null; this.analyser = null; }
  level() {
    if (!this.analyser) return 0;
    this.analyser.getByteTimeDomainData(this.data);
    let sum = 0;
    for (const v of this.data) { const x = (v - 128) / 128; sum += x * x; }
    return Math.min(1, Math.sqrt(sum / this.data.length) * 5);
  }
}

// ------------------------------------------------------------------ speech out
const PREFERRED_VOICES = [
  /andrew.*multilingual.*natural/i, /brian.*multilingual.*natural/i, /ava.*multilingual.*natural/i,
  /emma.*multilingual.*natural/i, /andrew.*natural/i, /brian.*natural/i, /ryan.*natural/i, /christopher.*natural/i,
  /guy.*natural/i, /eric.*natural/i, /aria.*natural/i, /jenny.*natural/i, /sonia.*natural/i, /natural/i,
  /google us english/i, /google uk english male/i, /premium/i, /enhanced/i, /daniel/i, /samantha/i];

// Edge and Chrome load their best (online, neural) voices a moment after the page opens. Don't start
// talking with a robotic fallback voice before they arrive.
const voiceGate = { since: performance.now() };
function voicesReady() {
  if (!('speechSynthesis' in window)) return true;
  const voices = speechSynthesis.getVoices();
  if (settings.voiceURI && voices.some((v) => v.voiceURI === settings.voiceURI)) return true;
  if (voices.some((v) => /natural|google|premium|enhanced/i.test(v.name))) return true;
  return performance.now() - voiceGate.since > 3000;
}
if ('speechSynthesis' in window) speechSynthesis.addEventListener?.('voiceschanged', () => mouth?.pump());

function pickVoice(voices) {
  if (settings.voiceURI) {
    const v = voices.find((x) => x.voiceURI === settings.voiceURI);
    if (v) return v;
  }
  const en = voices.filter((v) => /^en/i.test(v.lang));
  for (const re of PREFERRED_VOICES) {
    const v = en.find((x) => re.test(x.name));
    if (v) return v;
  }
  return en.find((v) => /en-GB/i.test(v.lang)) || en[0] || voices[0] || null;
}

function speakable(text) {
  return text
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/https?:\/\/\S+/g, 'the link')
    .replace(/[*_#`>|~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

class Mouth {
  constructor(onChange) {
    this.q = [];
    this.buf = '';
    this.speaking = false;
    this.gen = 0;
    this.onChange = onChange;
    this.supported = 'speechSynthesis' in window;
  }
  feed(delta) {
    if (!settings.speak || !this.supported || this.hushed) return;
    this.buf += delta;
    const re = /[.!?…]+["'”’)\]]*\s+|\n+/;
    let m;
    while ((m = re.exec(this.buf))) {
      const end = m.index + m[0].length;
      this.enqueue(this.buf.slice(0, end));
      this.buf = this.buf.slice(end);
    }
  }
  flush() { if (this.buf.trim()) this.enqueue(this.buf); this.buf = ''; }
  say(text) {
    if (!settings.speak || !this.supported || this.hushed) return;
    this.flush();
    this.feed(text + ' ');
    this.flush();
  }
  enqueue(text) {
    const t = speakable(text);
    if (!/[\p{L}\p{N}]/u.test(t)) return;
    this.q.push(t);
    this.pump();
  }
  unblock() {
    if (!this.blocked) return;
    this.blocked = false;
    this.pump();
  }
  pump() {
    if (this.speaking || this.blocked || !this.q.length) return;
    if (!voicesReady()) { clearTimeout(this.waitVoices); this.waitVoices = setTimeout(() => this.pump(), 150); return; }
    let text = this.q.shift();
    while (this.q.length && text.length + this.q[0].length < 400) text += ' ' + this.q.shift();
    const gen = this.gen;
    const u = new SpeechSynthesisUtterance(text);
    const said = echo.add(text);
    this.said = said;
    const voice = pickVoice(speechSynthesis.getVoices());
    if (voice) { u.voice = voice; u.lang = voice.lang; }
    u.rate = Number(settings.rate) || 1;
    u.onboundary = () => orb.kick();
    let finished = false;
    const finish = () => {
      if (finished || gen !== this.gen) return;
      finished = true;
      clearTimeout(watchdog);
      said.end = Date.now();
      this.speaking = false;
      if (this.q.length) this.pump(); else this.onChange(false);
    };
    u.onend = finish;
    u.onerror = (e) => {
      if (e.error === 'not-allowed' && gen === this.gen) {
        // The browser wants a click before it will talk: keep the sentence and ask for one.
        finished = true;
        clearTimeout(watchdog);
        said.end = Date.now();
        this.speaking = false;
        this.q.unshift(text);
        this.blocked = true;
        this.onChange(false);
        needActivation();
        return;
      }
      finish();
    };
    // Some browsers occasionally never fire onend; don't let the queue stall.
    const watchdog = setTimeout(finish, 3000 + text.length * 110 / u.rate);
    this.speaking = true;
    this.onChange(true);
    speechSynthesis.speak(u);
  }
  // The user talked over JARVIS: stop, and don't speak the rest of this reply (it still appears on screen).
  hush() {
    this.hushed = true;
    this.cancel();
  }
  cancel() {
    this.gen++;
    if (this.said && !this.said.end) this.said.end = Date.now();
    this.q = [];
    this.buf = '';
    this.blocked = false;
    if (this.supported) speechSynthesis.cancel();
    if (this.speaking) { this.speaking = false; this.onChange(false); }
  }
}

// ------------------------------------------------------------------ speech in
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

class Ears {
  constructor({ onInterim, onFinal, onState }) {
    Object.assign(this, { onInterim, onFinal, onState });
    this.wanted = false;
    this.rec = null;
    this.backoff = 250;
  }
  get supported() { return !!SR; }
  start() {
    if (!SR) return;
    this.wanted = true;
    if (!this.rec) this.spawn();
  }
  stop() {
    this.wanted = false;
    try { this.rec?.abort(); } catch { /* already stopped */ }
    this.rec = null;
    this.onState('off');
  }
  // Throw away what the recognizer has heard so far (JARVIS's own voice) and start listening fresh.
  flush() {
    const rec = this.rec;
    if (!rec) return;
    rec.onresult = null;
    this.onInterim('');
    try { rec.abort(); } catch { /* already stopped */ }
  }
  spawn() {
    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = settings.lang || navigator.language || 'en-US';
    rec.onstart = () => { this.backoff = 250; this.onState('on'); };
    rec.onresult = (e) => {
      if (rec !== this.rec) return; // flushed: these are leftovers of JARVIS's own voice
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) this.onFinal(r[0].transcript.trim());
        else interim += r[0].transcript;
      }
      this.onInterim(interim.trim());
    };
    rec.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        this.wanted = false;
        this.onState('denied');
      } else if (e.error === 'audio-capture') {
        this.onState('nomic');
      } else if (e.error === 'network') {
        this.backoff = Math.min(this.backoff * 2, 8000);
      }
    };
    rec.onend = () => {
      this.rec = null;
      this.onInterim('');
      if (this.wanted) setTimeout(() => { if (this.wanted && !this.rec) this.spawn(); }, this.backoff);
      else this.onState('off');
    };
    try { rec.start(); this.rec = rec; }
    catch { setTimeout(() => { if (this.wanted && !this.rec) this.spawn(); }, 500); }
  }
}

// ------------------------------------------------------------------ desktop agent link
class AgentLink {
  constructor(onEvent, onStatus) {
    this.onEvent = onEvent;
    this.onStatus = onStatus;
    this.ws = null;
    this.online = false;
    this.retry = 1500;
    this.authFailed = false;
    this.info = null;
  }
  connect() {
    clearTimeout(this.timer);
    if (!settings.token) { this.onStatus('unpaired'); return; }
    let ws;
    try { ws = new WebSocket(settings.agentUrl); }
    catch { this.onStatus('offline'); this.schedule(); return; }
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: 'hello', token: settings.token }));
    ws.onmessage = (e) => {
      let ev;
      try { ev = JSON.parse(e.data); } catch { return; }
      if (ev.type === 'ready') {
        this.online = true;
        this.retry = 1500;
        this.info = ev;
        this.onStatus('agent', ev);
      } else if (ev.type === 'auth_failed') {
        this.authFailed = true;
        this.onStatus('auth');
      } else {
        this.onEvent(ev);
      }
    };
    ws.onclose = () => {
      const was = this.online;
      this.online = false;
      if (this.ws === ws) this.ws = null;
      if (!this.authFailed) { this.onStatus('offline', { was }); this.schedule(); }
    };
    ws.onerror = () => { /* onclose follows */ };
  }
  schedule() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.connect(), this.retry);
    this.retry = Math.min(this.retry * 1.6, 10000);
  }
  send(obj) {
    if (this.ws && this.online) { this.ws.send(JSON.stringify(obj)); return true; }
    return false;
  }
  reconnect() {
    this.authFailed = false;
    this.retry = 1500;
    const old = this.ws;
    this.ws = null;
    this.online = false;
    try { old?.close(); } catch { /* closed */ }
    this.connect();
  }
}

// ------------------------------------------------------------------ UI helpers
const feed = $('#feed');
const timeline = $('#timeline');
const orb = new Orb($('#orb'));
const mic = new MicMeter();

function scrollFeed() { feed.scrollTop = feed.scrollHeight; }
function hideEmpty() { $('#emptyState')?.remove(); }

function addMsg(role, text, extra = '') {
  hideEmpty();
  const el = document.createElement('div');
  el.className = `msg ${role} ${extra}`.trim();
  el.textContent = text;
  feed.appendChild(el);
  scrollFeed();
  return el;
}
const addNote = (text) => addMsg('note', text);

function clock() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function addAction(label, kind = '') {
  const li = document.createElement('li');
  if (kind) li.className = kind;
  li.innerHTML = '<span class="tick"></span><span class="label"></span><span class="t"></span>';
  li.querySelector('.label').textContent = label;
  li.querySelector('.t').textContent = clock();
  timeline.prepend(li);
  while (timeline.children.length > 40) timeline.lastChild.remove();
}

function setScreen(src, w, h) {
  const frame = $('#visionFrame');
  const img = $('#screenImg');
  img.src = src;
  frame.style.aspectRatio = `${w} / ${h}`;
  frame.classList.add('has-img');
  app.screen = { w, h };
  $('#visionMeta').textContent = `${w}×${h} · ${clock()}`;
  const scan = document.createElement('div');
  scan.className = 'scan';
  $('#markers').appendChild(scan);
  setTimeout(() => scan.remove(), 1000);
}

function markAt(coord) {
  if (!app.screen || !Array.isArray(coord) || coord.length !== 2) return;
  const m = document.createElement('div');
  m.className = 'marker';
  m.style.left = `${(coord[0] / app.screen.w) * 100}%`;
  m.style.top = `${(coord[1] / app.screen.h) * 100}%`;
  $('#markers').appendChild(m);
  setTimeout(() => m.remove(), 1500);
}

const STATE_LABELS = { listening: 'Listening', thinking: 'Thinking', acting: 'Working', speaking: 'Speaking', error: 'Error' };

function refreshState() {
  let s = 'idle';
  if (Date.now() < app.errorUntil) s = 'error';
  else if (app.speaking) s = 'speaking';
  else if (app.busy) s = app.phase;
  else if (app.active || app.awaiting) s = 'listening';
  body.dataset.state = s;
  body.classList.toggle('busy', app.busy);
  orb.state = s;
  let label = STATE_LABELS[s];
  if (!label) {
    const word = (settings.wakeWord || 'jarvis').replace(/^./, (c) => c.toUpperCase());
    label = ears.wanted ? `Say “${word}”` : 'Standing by';
  }
  $('#stateLabel').textContent = label;
}

function setProgress(text) { $('#progressLine').textContent = text; }

// ------------------------------------------------------------------ speech wiring
const mouth = new Mouth((speaking) => {
  app.speaking = speaking;
  // The recognizer heard JARVIS talking: start fresh for the user, unless they've already started.
  if (!speaking && Date.now() - (app.bargeIn || 0) > 1500 && !(app.interim && userTalking(echo.hear(app.interim), false))) ears.flush();
  if (!speaking && app.followUp && !app.busy) {
    app.followUp = false;
    armListening(followUpMs(), false);
  }
  refreshState();
});

const WAKE_VARIANTS = { jarvis: ['jarvis', 'jarvas', 'jervis', 'javis', 'jarviss'] };
function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
function wakeRegex() {
  const w = (settings.wakeWord || 'jarvis').trim().toLowerCase();
  const words = (WAKE_VARIANTS[w] || [w]).map(escapeRe).join('|');
  return new RegExp(`(?:\\b(?:hey|hi|ok|okay|yo)\\s+)?\\b(?:${words})\\b[\\s,.!?:;-]*`, 'i');
}
// Only a whole stop phrase counts ("stop", "okay stop listening", "that's all, thanks"); "stop the music" or
// "cancel my meeting" are commands for Claude.
const STOP_RE = /^(?:(?:ok(?:ay)?|please|jarvis|hey|alright|all right)[\s,]+)*(?:stop(?: it| that| listening| talking)?|cancel(?: it| that)?|abort|halt|never\s*mind|shut up|be quiet|quiet|enough|that'?s (?:all|it|enough)|that is all|go to sleep|pause|sleep)(?:[\s,]+(?:please|now|for now|jarvis|thanks|thank you))*[\s.!]*$/i;
const isStop = (t) => t.length < 60 && STOP_RE.test(t.trim());

let awaitTimer = null;
// How long JARVIS keeps listening for a follow-up after it finishes talking.
const followUpMs = () => 8000;
function armListening(ms = 8000, withChime = true) {
  if (!ears.supported) { $('#cmdInput').focus(); return; }
  if (!ears.wanted) { ears.start(); app.tempEars = true; }
  app.awaiting = true;
  if (withChime) chime(1046, 0.08);
  clearTimeout(awaitTimer);
  awaitTimer = setTimeout(disarm, ms);
  refreshState();
}
function disarm() {
  clearTimeout(awaitTimer);
  app.awaiting = false;
  if (app.tempEars && !settings.wake) { ears.stop(); }
  app.tempEars = false;
  refreshState();
}

// Active mode: everything the user says is a command, until they say "stop". Then JARVIS pauses and
// waits for the wake word.
function activate(withChime = true) {
  if (!ears.supported) { $('#cmdInput').focus(); return; }
  if (!ears.wanted) startListening();
  const was = app.active;
  app.active = true;
  clearTimeout(awaitTimer);
  app.awaiting = false;
  if (withChime && !was) chime(1046, 0.08);
  $('#micBtn').setAttribute('aria-pressed', 'true');
  refreshState();
}
function pause() {
  const was = app.active;
  app.active = false;
  disarm();
  if (!settings.wake) stopListening(); // phones: stop the mic entirely to save battery
  $('#micBtn').setAttribute('aria-pressed', 'false');
  if (was) {
    chime(520, 0.1);
    const word = (settings.wakeWord || 'jarvis').replace(/^./, (c) => c.toUpperCase());
    addNote(settings.wake ? `Paused. Say “${word}” when you need me.` : 'Paused. Tap the mic when you need me.');
  }
  refreshState();
}
const FILLER_RE = /^(?:u+m+|u+h+|h+m+|a+h+|e+r+|m+h*m+)[.!?]*$/i;

// Echo guard: the microphone hears JARVIS's own voice. Speech recognition rarely transcribes it word for word, so
// compare word by word with what JARVIS is saying right now (or finished saying a moment ago).
// ---- telling the user's voice from JARVIS's own (tested by tools/echo_test.mjs) ----
// The microphone hears JARVIS too, and speech recognition writes its words back differently ("4:30" for "four thirty",
// "GLAP" for "GLEP"), so compare words loosely: numbers spelled out, shared stems, and the same consonants.
const NUM1 = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
const NUM10 = ',,twenty,thirty,forty,fifty,sixty,seventy,eighty,ninety'.split(',');
const ORDS = { one: 'first', two: 'second', three: 'third', five: 'fifth', eight: 'eighth', nine: 'ninth', twelve: 'twelfth' };
function numWords(n) {
  if (!Number.isFinite(n) || n >= 1e9) return String(n);
  if (n < 20) return NUM1[n];
  if (n < 100) return NUM10[Math.floor(n / 10)] + (n % 10 ? ' ' + NUM1[n % 10] : '');
  if (n < 1000) return NUM1[Math.floor(n / 100)] + ' hundred' + (n % 100 ? ' ' + numWords(n % 100) : '');
  if (n < 1e6) return numWords(Math.floor(n / 1000)) + ' thousand' + (n % 1000 ? ' ' + numWords(n % 1000) : '');
  return numWords(Math.floor(n / 1e6)) + ' million' + (n % 1e6 ? ' ' + numWords(n % 1e6) : '');
}
function ordinalWords(n) {
  const w = numWords(n).split(' ');
  const last = w.pop();
  w.push(ORDS[last] || (last.endsWith('y') ? last.slice(0, -1) + 'ieth' : last + 'th'));
  return w.join(' ');
}
function speechNorm(text) {
  return text.toLowerCase()
    .replace(/[’‘`]/g, "'")
    .replace(/(\d),(?=\d{3}\b)/g, '$1')
    .replace(/\b(\d{1,2}):00\b/g, (_, h) => ` ${numWords(+h)} `)
    .replace(/\b(\d{1,2}):(\d{2})\b/g, (_, h, m) => ` ${numWords(+h)} ${m[0] === '0' ? 'oh ' : ''}${numWords(+m)} `)
    .replace(/\b(\d+)(?:st|nd|rd|th)\b/g, (_, n) => ` ${ordinalWords(+n)} `)
    .replace(/\d+/g, (n) => ` ${numWords(+n)} `)
    .replace(/%/g, ' percent ').replace(/&/g, ' and ')
    .replace(/'s\b/g, '')
    .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}
// Small words carry no evidence either way: everyone says them.
const SMALL_WORDS = new Set(('the a an and or but of to in on at is are was were be been being it its i you me my your our we he she they them their ' +
  'there here this that these those for with from so do does did done if as by not no yes can could will would should just about ' +
  'what which who how when where why then than up out all any some one also have has had get got let im youre thats theres ' +
  'okay ok oh um uh like well yeah yep sure right now').split(' '));
const skeleton = (w) => w.replace(/[aeiouyhw]/g, '').replace(/(.)\1+/g, '$1');
function prefixLen(a, b) { let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++; return i; }
function sameWord(a, b) {
  if (a === b) return true;
  if (a.length < 4 || b.length < 4) return false;
  const p = prefixLen(a, b);
  if (p >= 6 || p >= Math.min(a.length, b.length)) return true; // celebrate ~ celebration, email ~ emails
  const sa = skeleton(a), sb = skeleton(b);
  return sa.length >= 3 && sa === sb; // GLAP ~ GLEP, Petrosky ~ Petrowski
}
// What was heard, set against what JARVIS has just been saying (`said`, already speechNorm'ed). JARVIS's own words at
// the start ("…what do you need next? Check my email") are cut off, and the rest is judged on its own.
function hearing(heard, said) {
  const all = speechNorm(heard).split(' ').filter(Boolean);
  const ref = [...new Set(said.split(' ').filter(Boolean))];
  const own = (w) => ref.some((r) => sameWord(w, r));
  const marks = all.map((w) => (SMALL_WORDS.has(w) || w.length < 3 ? 'small' : own(w) ? 'echo' : 'new'));
  let cut = 0, echoes = 0;
  for (let i = 0; i < all.length && marks[i] !== 'new'; i++) if (marks[i] === 'echo') { echoes++; cut = i + 1; }
  if (echoes < 2) cut = 0;
  const words = all.slice(cut), m = marks.slice(cut);
  const phrase = all.join(' ');
  return {
    words: words.length,
    content: m.filter((x) => x !== 'small').length,
    fresh: m.filter((x) => x === 'new').length,
    inside: !!phrase && (' ' + said + ' ').includes(' ' + phrase + ' '),
    cut,
    rest: words.join(' '),
  };
}
// Is this the user talking (rather than JARVIS's voice coming back)? `strict` while JARVIS is talking.
function userTalking(h, strict) {
  if (!h.words || h.inside) return false;
  if (!h.content) return !h.cut && h.words >= (strict ? 3 : 2); // "are you there"
  if (strict) return h.fresh / h.content >= 0.5 && ((h.words >= 3 && h.fresh >= 2) || h.words >= 4);
  return h.fresh >= 2 || (h.fresh >= 1 && h.fresh / h.content >= 0.5);
}
// ---- end of voice matching ----

const echo = {
  items: [],
  norm: (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim(),
  add(text) {
    const n = speechNorm(text);
    const now = Date.now();
    this.items = this.items.filter((i) => !i.end || now - i.end < 10000);
    const item = { n, t: now, end: 0 };
    if (n) this.items.push(item);
    return item;
  },
  // What JARVIS is saying or said in the last few seconds (late recognition results can still be its voice).
  live() {
    const now = Date.now();
    return this.items.filter((i) => !i.end || now - i.end < 3500);
  },
  said() { return this.live().map((i) => i.n).join(' '); },
  hear(text) { return hearing(text, this.said()); },
};

// Show what the user is saying as a caption on the desktop overlay.
let heardAt = 0;
function shareHeard(text, final = false) {
  const now = Date.now();
  if (!app.link.online || (!final && now - heardAt < 200)) return;
  heardAt = now;
  app.link.send({ type: 'heard', text });
}

// While JARVIS talks, the microphone hears its voice as well as the user's. Words that aren't JARVIS's own mean the
// user is talking over it: it stops talking at once and listens. "Stop" (or "cancel", "never mind"...) also stops the
// work it's doing. Its own voice is recognized and ignored.
const HALT_RE = /\b(stop|enough|cancel|never ?mind|shut up|be quiet|quiet)\b/i;
const HOLD_RE = /\b(wait|hold on|hang on|pause|one sec(?:ond)?|excuse me|no no|listen)\b/i;
const letters = (t) => t.replace(/[^\p{L}\p{N}]/gu, '').length;

// What to do about something heard while JARVIS is talking: null (its own voice), or how to interrupt.
function interruptIn(text) {
  const said = echo.said();
  const tail = text.trim().split(/\s+/).slice(-5).join(' ');
  const word = (re) => { const m = tail.match(re); return m && !(' ' + said + ' ').includes(' ' + speechNorm(m[0]) + ' ') ? m[0] : null; };
  if (word(HALT_RE)) return { halt: true };
  if (wakeRegex().test(tail) || word(HOLD_RE)) return { halt: false };
  return userTalking(hearing(text, said), true) ? { halt: false } : null;
}

function interruptSpeech(how) {
  if (how.halt) {
    dropPending();
    stopAll(false); // stop talking and stop the task
    if (settings.stayActive) pause(); else disarm();
    return;
  }
  app.bargeIn = Date.now();
  mouth.hush(); // stop talking, and stay quiet for the rest of this reply; keep listening to the user
  if (settings.stayActive) activate(false); else armListening(10000, false);
}

// Everything said in one go becomes one request: wait for a short pause (longer if the sentence trails off
// on "and", "because"…) and send the whole thing, instead of sending each fragment the recognizer finalizes.
const pending = { text: '', timer: null };
const DANGLING_RE = /\b(?:and|but|or|so|because|then|to|the|a|an|of|with|for|my|your|that|which|if|when|about|in|on|at|is|are|was|i|um|uh|like)[\s.,]*$/i;
function queueSpeech(t) {
  pending.text = (pending.text ? pending.text + ' ' : '') + t;
  $('#interim').textContent = pending.text;
  clearTimeout(pending.timer);
  pending.timer = setTimeout(sendPending, DANGLING_RE.test(pending.text) ? 2400 : 1100);
}
function sendPending() {
  clearTimeout(pending.timer);
  const t = pending.text.trim();
  pending.text = '';
  $('#interim').textContent = '';
  if (!t || FILLER_RE.test(t) || letters(t) < 2) return;
  if (app.awaiting) disarm();
  shareHeard(t, true);
  submitCommand(t); // a new request interrupts whatever JARVIS was doing
}
function dropPending() {
  clearTimeout(pending.timer);
  pending.text = '';
}

function onFinal(text) {
  const t = text.trim();
  if (!t) return;
  let cmd = t;
  if (app.speaking) {
    const how = interruptIn(t);
    if (!how) return; // JARVIS's own voice
    interruptSpeech(how);
    if (how.halt) return;
  }
  if (echo.live().length) {
    const h = echo.hear(t);
    if (!userTalking(h, false)) return; // the tail end of JARVIS's own voice
    cmd = h.rest; // drop JARVIS's words picked up just before the user's
  }

  // "stop" stops whatever JARVIS is doing and pauses it until the wake word.
  if (isStop(cmd)) {
    dropPending();
    stopAll(false);
    if (settings.stayActive) pause(); else disarm();
    return;
  }

  const m = cmd.match(wakeRegex());
  if (m) {
    // "Jarvis, open Notepad" or "Open Notepad, Jarvis": take the words after the wake word, else before it.
    const after = cmd.slice(m.index + m[0].length).trim();
    const before = cmd.slice(0, m.index).replace(/[\s,.!?:;-]+$/, '').trim();
    const said = letters(after) >= 2 ? after : before;
    if (settings.stayActive) activate(); else if (!app.awaiting) armListening(10000);
    if (letters(said) >= 2) queueSpeech(said);
    return;
  }

  if (FILLER_RE.test(cmd) || letters(cmd) < 2) return;
  if (app.active || app.awaiting) {
    if (app.awaiting) { clearTimeout(awaitTimer); awaitTimer = setTimeout(disarm, 10000); }
    queueSpeech(cmd);
  }
  // Otherwise JARVIS is paused and this wasn't addressed to it: ignore.
}

function onInterim(text) {
  const el = $('#interim');
  app.interim = text || '';
  if (!text) { if (!pending.text) el.textContent = ''; return; }
  if (app.speaking) {
    const how = interruptIn(text);
    if (!how) return; // JARVIS's own voice
    interruptSpeech(how);
    if (how.halt) return;
  }
  if (echo.live().length && !userTalking(echo.hear(text), false)) return;
  const addressed = wakeRegex().test(text);
  if (addressed || app.active || app.awaiting) {
    el.textContent = (pending.text ? pending.text + ' ' : '') + text;
    shareHeard(el.textContent);
    if (pending.text) { // still talking: hold the request until they finish
      clearTimeout(pending.timer);
      pending.timer = setTimeout(sendPending, 2500);
    }
    if (addressed && !app.active && !app.awaiting) {
      if (settings.stayActive) activate(false);
      else { app.awaiting = true; clearTimeout(awaitTimer); awaitTimer = setTimeout(disarm, 10000); }
      refreshState();
    }
  }
}

const ears = new Ears({
  onInterim,
  onFinal,
  onState: (s) => {
    const btn = $('#micBtn');
    btn.setAttribute('aria-pressed', String(ears.wanted && settings.wake));
    if (s === 'denied') {
      micPermission().then((state) => {
        if (state === 'denied') {
          addMsg('jarvis', 'I need microphone permission to hear you. Allow it in the browser’s site settings, then press the mic button.', 'error');
          settings.wake = false; store.save(settings);
          btn.setAttribute('aria-pressed', 'false');
        } else {
          // Permission isn't denied; the browser just wants a click first.
          app.resumeEars = true;
          needActivation();
        }
      });
    } else if (s === 'nomic') {
      addNote('No microphone found.');
    }
    refreshState();
  },
});

async function micPermission() {
  try { return (await navigator.permissions.query({ name: 'microphone' })).state; }
  catch { return 'unknown'; }
}

// Shown when the browser blocks audio or the mic until the page gets a click.
function needActivation() {
  $('#activate').hidden = false;
}
function activateFromGesture() {
  if ($('#activate').hidden) return;
  $('#activate').hidden = true;
  try { audioCtx?.resume(); } catch { /* ignore */ }
  mouth.unblock();
  if (app.resumeEars && settings.wake) { app.resumeEars = false; startListening(); }
}
document.addEventListener('pointerdown', activateFromGesture, true);
document.addEventListener('keydown', activateFromGesture, true);

function startListening() {
  if (!ears.supported) return;
  ears.start();
  mic.start();
  $('#micBtn').setAttribute('aria-pressed', 'true');
  refreshState();
}
function stopListening() {
  ears.stop();
  mic.stop();
  disarm();
  $('#micBtn').setAttribute('aria-pressed', 'false');
  refreshState();
}

// Feed the orb with mic level while listening.
setInterval(() => { orb.level = app.speaking ? 0 : mic.level() * (ears.wanted ? 1 : 0); }, 50);

// ------------------------------------------------------------------ commands
function submitCommand(text) {
  text = text.trim();
  if (!text) return;
  app.lastUserEl = addMsg('user', text);
  mouth.cancel();
  mouth.hushed = false;
  app.replyEl = null;
  app.replyText = '';
  app.followUp = false;
  app.progress = '';
  setProgress('');
  app.busy = true;
  app.phase = 'thinking';
  refreshState();

  if (app.link.online) {
    app.link.send({ type: 'command', text });
  } else if (settings.apiKey) {
    runInBrowser(text);
  } else {
    app.busy = false;
    const msg = settings.token
      ? 'I can’t reach the desktop agent. Start JARVIS on your PC, or add an API key in settings to use browser mode.'
      : 'I’m not connected to your computer yet. Run start-jarvis on your PC to pair, or add an API key in settings for browser mode.';
    jarvisSay(msg);
    refreshState();
  }
}

function jarvisSay(text, extra = '') {
  addMsg('jarvis', text, extra);
  mouth.say(text);
}

async function runInBrowser(text) {
  if (!app.brain) {
    try {
      const { BrowserBrain } = await import('./brain-browser.js');
      app.brain = new BrowserBrain(handleEvent);
    } catch (err) {
      handleEvent({ type: 'error', message: 'Couldn’t load browser mode. Check your connection.' });
      handleEvent({ type: 'done' });
      return;
    }
  }
  app.brain.run(text, settings.apiKey);
}

function stopAll(note = true) {
  mouth.cancel();
  disarm();
  if (app.busy) {
    if (app.link.online) app.link.send({ type: 'stop' });
    app.brain?.stop();
    app.busy = false;
    if (note) addNote('Stopped.');
  }
  setProgress('');
  refreshState();
}

function resetConversation() {
  stopAll();
  app.link.send({ type: 'reset' });
  app.brain?.reset();
  feed.innerHTML = '';
  timeline.innerHTML = '';
  addNote('New conversation.');
}

// Events from the agent (or browser brain) drive the whole UI.
function handleEvent(ev) {
  switch (ev.type) {
    case 'status':
      if (ev.state === 'idle') break;
      app.phase = ev.state === 'acting' ? 'acting' : 'thinking';
      refreshState();
      break;
    case 'delta': {
      if (!app.replyEl) { app.replyEl = addMsg('jarvis', ''); app.replyText = ''; }
      app.replyText += ev.text;
      app.replyEl.textContent = app.replyText.trimStart();
      scrollFeed();
      mouth.feed(ev.text);
      break;
    }
    case 'progress':
      if (ev.reset) app.progress = '';
      app.progress += ev.text || '';
      setProgress(app.progress.trim().slice(-140));
      break;
    case 'ignored': // Claude recognized JARVIS's own voice, not the user's: forget that "request"
      app.lastUserEl?.remove();
      app.lastUserEl = null;
      break;
    case 'say':
      mouth.flush();
      app.replyEl = null;
      jarvisSay(ev.text);
      break;
    case 'action': {
      const search = ev.tool === 'web_search';
      addAction(ev.label || ev.tool, search ? 'search' : '');
      if (!search) { app.phase = 'acting'; refreshState(); }
      const inp = ev.input || {};
      if (inp.start_coordinate) markAt(inp.start_coordinate);
      if (inp.coordinate) markAt(inp.coordinate);
      break;
    }
    case 'screen':
      setScreen(ev.image, ev.w, ev.h);
      break;
    case 'link': {
      const host = (() => { try { return new URL(ev.url).host; } catch { return ev.url; } })();
      const el = addMsg('note', '');
      const a = document.createElement('a');
      a.href = ev.url; a.target = '_blank'; a.rel = 'noopener'; a.className = 'chip link';
      a.textContent = `Open ${host}`;
      el.appendChild(a);
      break;
    }
    case 'error':
      mouth.flush();
      app.replyEl = null;
      jarvisSay(ev.message || 'Something went wrong.', 'error');
      if (ev.need_key) renderKeyCard(true);
      app.errorUntil = Date.now() + 2500;
      setTimeout(refreshState, 2600);
      break;
    case 'done':
      mouth.flush();
      app.busy = false;
      app.followUp = !app.active && /\?\s*$/.test(app.replyText.trim());
      if (app.followUp && !app.speaking) { app.followUp = false; armListening(followUpMs(), false); }
      app.replyEl = null;
      setProgress('');
      refreshState();
      break;
    case 'job': {
      const verb = { running: 'started', done: 'finished', failed: 'failed', cancelled: 'cancelled' }[ev.status] || ev.status;
      addAction(`Claude Code job ${ev.id} ${verb}`, 'job');
      if (ev.status !== 'running' && ev.summary) addNote(`Job ${ev.id} ${verb}: ${ev.summary}`);
      break;
    }
    case 'key_result': {
      const card = $('#keyCard');
      if (ev.ok) {
        card?.remove();
        jarvisSay(ev.message);
      } else if (card) {
        card.querySelector('.kc-status').textContent = ev.message;
        card.querySelector('button').disabled = false;
        card.elements.key.focus();
      } else {
        addNote(ev.message);
      }
      break;
    }
    case 'stopped':
      app.busy = false;
      refreshState();
      break;
    case 'reset':
      break;
    case 'settings':
      if (ev.speed) setSpeedUI(ev.speed);
      break;
    default:
      break;
  }
}

// ------------------------------------------------------------------ connection status
function setSpeedUI(speed) {
  document.querySelectorAll('#speedSeg button').forEach((b) => b.setAttribute('aria-checked', String(b.dataset.speed === speed)));
}

function onLinkStatus(status, info) {
  const pill = $('#linkPill');
  const text = $('#linkText');
  const seg = $('#speedSeg');
  seg.hidden = status !== 'agent';
  if (status === 'agent') {
    pill.dataset.link = 'agent';
    text.textContent = 'Desktop online';
    if (info.speed !== settings.speed && info.speeds?.includes(settings.speed)) app.link.send({ type: 'settings', speed: settings.speed });
    setSpeedUI(settings.speed);
    if (info.screen) app.screen = app.screen || { w: info.screen.w, h: info.screen.h };
    renderPhone(info);
    renderKeyCard(info.needs_key === true);
    if (app.booted && !app.announcedLink) { app.announcedLink = true; addNote('Desktop agent connected.'); }
    return;
  }
  if (status === 'offline' && info?.was && app.busy && !settings.apiKey) {
    app.busy = false;
    addNote('Lost connection to the desktop agent.');
    refreshState();
  }
  if (status === 'offline' && info?.was) app.announcedLink = false;
  if (status === 'auth') {
    pill.dataset.link = 'error';
    text.textContent = 'Pair code rejected';
    return;
  }
  if (settings.apiKey) {
    pill.dataset.link = 'browser';
    text.textContent = 'Browser mode';
  } else {
    pill.dataset.link = 'offline';
    text.textContent = status === 'unpaired' ? 'Not paired' : 'Agent offline';
  }
}

// One-time setup: the agent has no Anthropic credentials yet, so ask for an API key right in the conversation.
function renderKeyCard(show) {
  let card = $('#keyCard');
  if (!show) { card?.remove(); return; }
  if (card) return;
  hideEmpty();
  card = document.createElement('form');
  card.id = 'keyCard';
  card.className = 'msg jarvis keycard';
  card.innerHTML = `
    <p class="kc-title">One step left: connect me to Claude</p>
    <p class="help">Paste your Anthropic API key. Create one at
      <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noopener">platform.claude.com → API keys</a>;
      it starts with <code>sk-ant-</code>. It is saved only on this computer.</p>
    <div class="kc-row">
      <input name="key" type="password" autocomplete="off" spellcheck="false" placeholder="sk-ant-…" aria-label="Anthropic API key">
      <button class="btn-primary" type="submit">Connect</button>
    </div>
    <p class="kc-status help" role="status"></p>`;
  card.addEventListener('submit', (e) => {
    e.preventDefault();
    const key = card.elements.key.value.trim();
    const status = card.querySelector('.kc-status');
    if (!key) { status.textContent = 'Paste the key first.'; return; }
    if (!app.link.online) { status.textContent = 'The desktop agent is offline. Start JARVIS first.'; return; }
    status.textContent = 'Checking the key with Anthropic…';
    card.querySelector('button').disabled = true;
    app.link.send({ type: 'set_key', key });
  });
  feed.appendChild(card);
  scrollFeed();
}

// ------------------------------------------------------------------ settings dialog
const dialog = $('#settings');
const form = $('#settingsForm');

// Phone access (agent started with JARVIS_REMOTE=true): show a QR code that opens JARVIS on the phone, paired.
function renderPhone(info) {
  const box = $('#phoneBox');
  const show = !!(info?.phone_link && info?.phone_qr) && SERVED_BY_AGENT;
  box.hidden = !show;
  if (!show) return;
  $('#phoneQr').src = info.phone_qr;
  $('#phoneLink').href = info.phone_link;
}

function fillVoices() {
  const sel = $('#voiceSelect');
  const voices = ('speechSynthesis' in window) ? speechSynthesis.getVoices() : [];
  const sorted = [...voices].sort((a, b) => (/^en/i.test(b.lang) - /^en/i.test(a.lang)) || a.name.localeCompare(b.name));
  sel.innerHTML = '';
  const auto = new Option('Auto (best available)', '');
  sel.appendChild(auto);
  for (const v of sorted) sel.appendChild(new Option(`${v.name} (${v.lang})`, v.voiceURI));
  sel.value = settings.voiceURI || '';
}
if ('speechSynthesis' in window) speechSynthesis.onvoiceschanged = fillVoices;

function openSettings() {
  fillVoices();
  form.agentUrl.value = settings.agentUrl;
  form.token.value = settings.token;
  form.apiKey.value = settings.apiKey;
  form.rate.value = settings.rate;
  $('#rateOut').textContent = Number(settings.rate).toFixed(2);
  form.lang.value = settings.lang;
  form.wake.checked = settings.wake;
  form.wakeWord.value = settings.wakeWord;
  form.speak.checked = settings.speak;
  form.stayActive.checked = settings.stayActive;
  form.agentUrl.disabled = SERVED_BY_AGENT;
  dialog.showModal();
}

form.rate.addEventListener('input', () => { $('#rateOut').textContent = Number(form.rate.value).toFixed(2); });

dialog.addEventListener('close', () => {
  if (dialog.returnValue !== 'save') return;
  const prev = { ...settings };
  settings = {
    ...settings,
    agentUrl: SERVED_BY_AGENT ? settings.agentUrl : (form.agentUrl.value.trim() || DEFAULTS.agentUrl),
    token: form.token.value.trim(),
    apiKey: form.apiKey.value.trim(),
    voiceURI: $('#voiceSelect').value,
    rate: Number(form.rate.value) || 1,
    lang: form.lang.value.trim(),
    wake: form.wake.checked,
    wakeWord: form.wakeWord.value.trim().toLowerCase() || 'jarvis',
    speak: form.speak.checked,
    stayActive: form.stayActive.checked,
  };
  store.save(settings);
  if (!settings.speak) mouth.cancel();
  if (settings.wake && !ears.wanted) startListening();
  if (!settings.wake && ears.wanted) stopListening();
  if (settings.lang !== prev.lang && ears.wanted) { ears.stop(); ears.start(); }
  if (settings.agentUrl !== prev.agentUrl || settings.token !== prev.token) app.link.reconnect();
  if (settings.apiKey !== prev.apiKey) app.brain?.reset();
  onLinkStatus(app.link.online ? 'agent' : (settings.token ? 'offline' : 'unpaired'), app.link.info || {});
  refreshState();
});

// ------------------------------------------------------------------ controls
$('#settingsBtn').addEventListener('click', openSettings);
$('#linkPill').addEventListener('click', openSettings);
$('#resetBtn').addEventListener('click', resetConversation);
$('#stopBtn').addEventListener('click', stopAll);
$('#orb').addEventListener('click', () => { mouth.cancel(); if (settings.stayActive) activate(); else armListening(); });
$('#micBtn').addEventListener('click', () => {
  if (!ears.supported) { addNote('Voice input needs Chrome or Edge. You can still type commands.'); return; }
  if (app.active) { stopAll(false); pause(); return; }
  if (!settings.wake && !IS_MOBILE) { settings.wake = true; store.save(settings); }
  mouth.cancel();
  if (settings.stayActive) activate(); else armListening();
});
document.querySelectorAll('#speedSeg button').forEach((b) => b.addEventListener('click', () => {
  settings.speed = b.dataset.speed;
  settings.speedChosen = true;
  store.save(settings);
  setSpeedUI(settings.speed);
  app.link.send({ type: 'settings', speed: settings.speed });
}));

$('#cmdForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const input = $('#cmdInput');
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  submitCommand(text);
});

document.addEventListener('keydown', (e) => {
  if (dialog.open || !app.booted) return;
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
  if (e.key === 'Escape') { stopAll(); return; }
  if (e.code === 'Space' && !typing && !e.repeat) { e.preventDefault(); mouth.cancel(); if (settings.stayActive) activate(); else armListening(); }
});

// ------------------------------------------------------------------ boot
function partOfDay() {
  const h = new Date().getHours();
  return h < 5 ? 'Hey there' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

async function boot() {
  if (app.booted) return;
  app.booted = true;
  if (!settings.booted) { settings.booted = true; store.save(settings); }
  $('#boot').classList.add('gone');
  chime(660, 0.12);
  setTimeout(() => chime(990, 0.14), 120);
  if (!ears.supported) addNote('Voice input needs Chrome or Edge. You can still type commands.');
  else if (settings.wake) { startListening(); if (settings.stayActive) activate(false); }
  refreshState();
  // Give the agent link a moment before the greeting.
  await new Promise((r) => setTimeout(r, app.link.online ? 0 : 900));
  let greet = `${partOfDay()}!`;
  if (app.link.online && app.link.info?.needs_key === true) {
    greet += ' One step left: paste your Anthropic API key into the box in the conversation panel.';
    app.announcedLink = true;
  } else if (app.link.online || settings.apiKey) {
    app.announcedLink = true;
    if (app.active) greet += ' I’m listening, so just tell me what you need. Say stop whenever you want me to pause.';
    else greet += ' Tap the mic whenever you want to talk.';
  } else greet += ' I can’t reach your computer yet. Start JARVIS on your PC.';
  jarvisSay(greet);
}

$('#bootBtn').addEventListener('click', boot);
document.addEventListener('keydown', (e) => { if (!app.booted && (e.key === 'Enter' || e.code === 'Space')) { e.preventDefault(); boot(); } });

app.link = new AgentLink(handleEvent, onLinkStatus);
// Test hook: lets automated checks feed simulated speech into JARVIS.
window.jarvisDebug = { app, onFinal, onInterim, mouth, settings, ears, mic, echo };
app.link.connect();
if (!settings.token) onLinkStatus('unpaired');
refreshState();

// Hands-free start: when the agent opens this window at login / after sleep (autostart=1),
// or on any later visit once the microphone has been allowed, skip the Initialize screen.
(async () => {
  const mic = await micPermission();
  if (LAUNCH.autostart || (settings.booted && mic === 'granted')) boot();
})();
