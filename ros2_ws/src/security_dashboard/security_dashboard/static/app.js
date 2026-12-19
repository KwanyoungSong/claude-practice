// 순찰 로봇 대시보드 (iPad Safari). 빌드 도구 없음.
'use strict';

const $ = (id) => document.getElementById(id);
const S = {
  patrol: null, vision: null, system: null, guard: null, pose: null, path: [], waypoints: [], mapMeta: null,
  incidents: new Map(), summary: null, frameAge: null, alarmIncident: null,
};
const LABEL_KO = { UNKNOWN: '미등록자', NO_FACE: '얼굴 미확인', REGISTERED: '등록자' };
const REASON_KO = {
  ready: '대기', stopped: '정지됨', patrol_started: '순찰 시작', round_complete: '순찰 완료',
  low_battery: '배터리 부족 복귀', return_home: '복귀', return_failed: '복귀 실패',
  all_waypoints_failed: '모든 지점 실패 (위치 확인 필요)', nav2_unavailable: 'Nav2 꺼짐',
  paused: '일시정지',
};

// ------------------------------------------------------------------ 유틸
const pad = (n) => String(n).padStart(2, '0');
const hms = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
const fmtTime = (ts) => hms(new Date(ts * 1000));
const fmtDate = (ts) => {
  const d = new Date(ts * 1000), now = new Date();
  const same = d.toDateString() === now.toDateString();
  return (same ? '' : `${d.getMonth() + 1}/${d.getDate()} `) + fmtTime(ts);
};
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reasonKo = (r) => {
  if (!r) return '–';
  if (REASON_KO[r]) return REASON_KO[r];
  const [k, v] = r.split(':');
  return ({ arrived: '도착', next: '이동', resume: '재개', investigating: '관찰 중', retry1: '재시도', retry2: '재시도' }[k] || k) + (v ? ` · ${v}` : '');
};

let toastTimer;
function toast(msg, kind = '') {
  const t = $('toast');
  t.textContent = msg;
  t.className = `toast ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), 3500);
}

async function post(url) {
  try {
    const r = await fetch(url, { method: 'POST' });
    if (r.status === 401) { location.href = '/login'; return; }
    const j = await r.json();
    toast(j.message || (j.ok ? '완료' : '실패'), j.ok ? 'ok' : 'err');
    return j;
  } catch (e) {
    toast('서버에 연결할 수 없습니다', 'err');
  }
}

// ------------------------------------------------------------------ 소리 (iOS 는 터치 후에만 재생 가능)
let audio = null, sirenTimer = null;
function unlockSound() {
  if (!audio) audio = new (window.AudioContext || window.webkitAudioContext)();
  audio.resume();
  beep(880, 0.12);
  $('soundBtn').classList.add('hidden');
}
function beep(freq, dur, when = 0) {
  if (!audio) return;
  const o = audio.createOscillator(), g = audio.createGain();
  o.type = 'square'; o.frequency.value = freq;
  g.gain.setValueAtTime(0.25, audio.currentTime + when);
  g.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + when + dur);
  o.connect(g).connect(audio.destination);
  o.start(audio.currentTime + when); o.stop(audio.currentTime + when + dur + 0.02);
}
function startSiren() {
  stopSiren();
  let n = 0;
  const cycle = () => { beep(960, 0.35); beep(640, 0.35, 0.4); if (++n > 40) stopSiren(); };
  cycle();
  sirenTimer = setInterval(cycle, 850);
}
function stopSiren() { clearInterval(sirenTimer); sirenTimer = null; }

// ------------------------------------------------------------------ 상태 표시
function renderPatrol() {
  const p = S.patrol;
  const badge = $('stateBadge');
  if (!p) { badge.textContent = '순찰 노드 없음'; badge.className = 'pill off'; return; }
  const ko = { IDLE: '대기', NAVIGATING: '이동 중', DWELLING: '감시 중', INVESTIGATING: '⚠ 관찰 중', RETURNING: '복귀 중', PAUSED: '⏸ 일시정지' };
  badge.textContent = ko[p.state] || p.state;
  badge.className = `pill state-${p.state}`;
  $('stReason').textContent = reasonKo(p.reason);
  $('stWaypoint').textContent = `${p.waypoint} (${p.index + 1}/${p.total_waypoints})`;
  $('stRound').textContent = p.round || '–';
  $('stLastEvent').textContent = p.last_event ? p.last_event.replace(/^(\w+)/, (m) => LABEL_KO[m] || m) : '–';
  const b = $('battery');
  b.textContent = p.voltage != null ? `🔋 ${p.voltage.toFixed(1)}V` : '🔋 –';
  b.classList.toggle('low', !!p.battery_low);
  const pb = $('pauseBtn');
  pb.dataset.patrol = p.state === 'PAUSED' ? 'resume' : 'pause';
  pb.textContent = p.state === 'PAUSED' ? '▶ 재개' : '⏸ 일시정지';
  document.querySelectorAll('[data-patrol]').forEach((el) => {
    const a = el.dataset.patrol;
    el.disabled = (a === 'start' && p.state !== 'IDLE') || (a === 'stop' && p.state === 'IDLE') ||
      (a === 'return_home' && p.state === 'RETURNING') || (a === 'pause' && p.state === 'IDLE');
  });
  drawMap();
}

function renderVision() {
  const v = S.vision;
  const info = $('visionInfo'), btn = $('visionBtn');
  if (!v) { info.textContent = '· 인식 노드 없음'; return; }
  info.textContent = v.enabled ? `· ${v.fps}fps · 등록 ${v.registered_users.length}명` : '· 인식 꺼짐';
  btn.dataset.vision = v.enabled ? 'disable' : 'enable';
  btn.textContent = v.enabled ? '👁 인식 끄기' : '👁 인식 켜기';
}

function renderSystem() {
  const s = S.system, el = $('sysInfo');
  if (!s) { el.classList.add('hidden'); return; }
  el.classList.remove('hidden');
  const t = s.temp_max != null ? `🌡${Math.round(s.temp_max)}° ` : '';
  el.textContent = `${t}CPU ${Math.round(s.cpu_pct)}% · MEM ${Math.round(s.mem_pct)}%`;
  el.title = (s.warnings || []).join(', ') || `디스크 여유 ${s.disk_free_gb}GB`;
  el.className = `pill ${(s.warnings || []).length ? 'hot' : ''}`;
}

function renderGuard() {
  const g = S.guard;
  $('guardBadge').classList.toggle('hidden', !(g && g.override));
  const b = $('estopBtn'), on = !!(g && g.estop);
  b.classList.toggle('active', on);
  b.textContent = on ? '⛔ 비상정지 해제' : '⛔ 비상정지';
  b.disabled = !g;
  b.title = g ? '' : 'cmd_vel_guard 미실행';
}

function renderSummary() {
  const c = S.summary && S.summary.counts;
  $('stToday').textContent = c ? `미등록 ${c.UNKNOWN} · 미확인 ${c.NO_FACE} · 등록자 ${c.REGISTERED}` : '–';
}

function renderVideoOverlay() {
  const stale = S.frameAge == null || S.frameAge > 5;
  $('videoOverlay').classList.toggle('hidden', !stale);
  $('videoOverlay').textContent = S.frameAge == null ? '카메라 영상 없음 (인식 노드 실행 필요)' : '영상 끊김…';
}

// ------------------------------------------------------------------ 알람
function renderIncidents() {
  const list = [...S.incidents.values()].sort((a, b) => b.last_ts - a.last_ts).slice(0, 30);
  const ul = $('incidents');
  ul.innerHTML = list.length ? '' : '<li class="empty">알람 없음</li>';
  for (const inc of list) {
    const li = document.createElement('li');
    li.className = `t${inc.type} ${inc.acked ? 'acked' : 'unacked'}`;
    const img = inc.snapshot ? `<img src="${esc(inc.snapshot)}" loading="lazy" alt="">` : `<div class="noimg">${inc.type === 1 ? '⚠️' : '❔'}</div>`;
    const dur = inc.last_ts - inc.start_ts > 1 ? ` ~ ${fmtTime(inc.last_ts)}` : '';
    li.innerHTML = `${img}<div class="info"><div class="what">${inc.type === 1 ? '⚠️' : '❔'} ${esc(LABEL_KO[inc.label] || inc.label)}${inc.count > 1 ? ` ×${inc.count}` : ''}</div>
      <div class="when">${fmtDate(inc.start_ts)}${dur}${inc.x != null ? ` · (${inc.x.toFixed(1)}, ${inc.y.toFixed(1)})` : ''}</div></div>
      ${inc.acked ? '<span class="muted">확인됨</span>' : `<button class="btn small" data-ack="${inc.id}">확인</button>`}`;
    li.addEventListener('click', (e) => { if (!e.target.dataset.ack) showAlarm(inc, false); });
    ul.appendChild(li);
  }
  const unacked = list.filter((i) => !i.acked).length;
  $('unackedCount').textContent = unacked;
  $('unackedCount').classList.toggle('hidden', unacked === 0);
  drawMap();
}

function showAlarm(inc, ring) {
  S.alarmIncident = inc;
  const box = $('alarm');
  box.className = `alarm t${inc.type}`;
  $('alarmTitle').textContent = inc.type === 1 ? '⚠️ 미등록자 감지' : '❔ 얼굴 미확인 인물';
  $('alarmMeta').textContent = `${fmtDate(inc.start_ts)}${inc.count > 1 ? ` · ${inc.count}회 감지` : ''}` +
    (inc.x != null ? ` · 로봇 위치 (${inc.x.toFixed(1)}, ${inc.y.toFixed(1)})` : '');
  const img = $('alarmImg');
  if (inc.snapshot) { img.src = inc.snapshot; img.classList.remove('hidden'); } else img.classList.add('hidden');
  $('alarmAck').classList.toggle('hidden', inc.acked);
  if (ring) { if (inc.type === 1) startSiren(); else { beep(700, 0.2); beep(700, 0.2, 0.3); } }
}
function hideAlarm() { $('alarm').classList.add('hidden'); stopSiren(); S.alarmIncident = null; }

function onIncident(inc) {
  S.incidents.set(inc.id, inc);
  renderIncidents();
  if (inc.new) {
    if (inc.type === 1 || !S.alarmIncident) showAlarm(inc, true);
  } else if (S.alarmIncident && S.alarmIncident.id === inc.id) {
    S.alarmIncident = inc;
    $('alarmMeta').textContent = `${fmtDate(inc.start_ts)} · ${inc.count}회 감지`;
    if (inc.snapshot) $('alarmImg').src = inc.snapshot;
    if (inc.acked) hideAlarm();
  }
}

// ------------------------------------------------------------------ 지도
const mapImg = new Image();
let mapVersion = null, drawQueued = false;
function loadMap(meta) {
  S.mapMeta = meta;
  if (meta.version === mapVersion) return;
  mapVersion = meta.version;
  mapImg.onload = () => { $('mapOverlay').classList.add('hidden'); drawMap(); };
  mapImg.src = `/api/map.png?v=${meta.version}`;
}
function drawMap() {
  if (drawQueued) return;
  drawQueued = true;
  requestAnimationFrame(() => { drawQueued = false; drawMapNow(); });
}
function drawMapNow() {
  const c = $('map'), m = S.mapMeta;
  const dpr = window.devicePixelRatio || 1;
  const W = c.clientWidth, H = c.clientHeight;
  if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const ctx = c.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (!m || !mapImg.complete || !mapImg.naturalWidth) return;
  const scale = Math.min(W / m.width, H / m.height);
  const ox = (W - m.width * scale) / 2, oy = (H - m.height * scale) / 2;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(mapImg, ox, oy, m.width * scale, m.height * scale);
  const px = (x, y) => [ox + ((x - m.origin_x) / m.resolution) * scale,
    oy + (m.height - (y - m.origin_y) / m.resolution) * scale];

  if (S.path.length > 1) {
    ctx.strokeStyle = 'rgba(59,130,246,.8)'; ctx.lineWidth = 2; ctx.beginPath();
    S.path.forEach(([x, y], i) => { const [a, b] = px(x, y); i ? ctx.lineTo(a, b) : ctx.moveTo(a, b); });
    ctx.stroke();
  }
  const cur = S.patrol ? S.patrol.index : -1;
  ctx.font = '12px -apple-system, sans-serif';
  S.waypoints.forEach((w, i) => {
    const [a, b] = px(w.x, w.y);
    ctx.fillStyle = i === cur ? '#f97316' : '#3b82f6';
    ctx.beginPath(); ctx.arc(a, b, i === cur ? 7 : 5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#0f172a'; ctx.fillText(w.name, a + 8, b - 6);
  });
  for (const inc of S.incidents.values()) {
    if (inc.acked || inc.x == null) continue;
    const [a, b] = px(inc.x, inc.y);
    ctx.strokeStyle = inc.type === 1 ? '#ef4444' : '#eab308'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(a, b, 11, 0, Math.PI * 2); ctx.stroke();
  }
  if (S.pose) {
    const [a, b] = px(S.pose.x, S.pose.y);
    ctx.save(); ctx.translate(a, b); ctx.rotate(-S.pose.yaw);
    ctx.fillStyle = '#22c55e'; ctx.strokeStyle = '#052e16'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(14, 0); ctx.lineTo(-9, 8); ctx.lineTo(-5, 0); ctx.lineTo(-9, -8); ctx.closePath();
    ctx.fill(); ctx.stroke(); ctx.restore();
  }
}
window.addEventListener('resize', drawMap);

// ------------------------------------------------------------------ 서버 푸시 (SSE)
function applyState(st) {
  S.patrol = st.patrol || null;
  S.vision = st.vision || null;
  S.system = st.system || null;
  S.guard = st.guard || null;
  S.pose = st.pose || null;
  S.path = st.path || [];
  S.waypoints = st.waypoints || [];
  S.summary = st.summary || null;
  S.frameAge = st.frame_age;
  S.incidents = new Map((st.incidents || []).map((i) => [i.id, i]));
  $('logoutForm').classList.toggle('hidden', !st.auth);
  if (st.map_meta) loadMap(st.map_meta);
  renderPatrol(); renderVision(); renderSystem(); renderGuard(); renderSummary(); renderIncidents(); renderVideoOverlay();
}

const handlers = {
  state: applyState,
  patrol: (d) => { S.patrol = d; renderPatrol(); },
  vision: (d) => { S.vision = d; renderVision(); },
  system: (d) => { S.system = d; renderSystem(); },
  guard: (d) => {
    const was = S.guard && S.guard.override;
    S.guard = d; renderGuard();
    if (d.override && !was) toast('📱 앱 조작 감지 — 순찰 일시정지', 'err');
  },
  pose: (d) => { S.pose = d; drawMap(); },
  path: (d) => { S.path = d; drawMap(); },
  waypoints: (d) => { S.waypoints = d; drawMap(); },
  map_meta: loadMap,
  incident: onIncident,
  incidents_acked: () => { for (const i of S.incidents.values()) i.acked = true; renderIncidents(); hideAlarm(); },
  event: (e) => {
    if (S.summary) { S.summary.counts[e.label] = (S.summary.counts[e.label] || 0) + 1; renderSummary(); }
    if (e.label === 'REGISTERED') toast(`👋 ${e.name} 확인`, 'ok');
  },
  heartbeat: (d) => { S.frameAge = d.frame_age; renderVideoOverlay(); },
};

let es = null, wasDown = false;
const reloadVideo = () => { $('video').src = `/stream.mjpg?t=${Date.now()}`; };
function connect() {
  if (es) es.close();
  es = new EventSource('/api/stream');
  es.onopen = () => {
    $('conn').textContent = '● 연결됨'; $('conn').className = 'pill on';
    if (wasDown) { wasDown = false; reloadVideo(); }   // 서버 재시작 후 영상 다시 연결
  };
  es.onmessage = (ev) => {
    const { kind, data } = JSON.parse(ev.data);
    (handlers[kind] || (() => {}))(data);
  };
  es.onerror = async () => {
    wasDown = true;
    $('conn').textContent = '● 연결 끊김'; $('conn').className = 'pill off';
    try { const r = await fetch('/api/state'); if (r.status === 401) location.href = '/login'; } catch (e) { /* 서버 꺼짐: EventSource 가 자동 재연결 */ }
  };
}

// ------------------------------------------------------------------ 이벤트 바인딩
document.querySelectorAll('[data-patrol]').forEach((el) =>
  el.addEventListener('click', () => {
    if (el.dataset.patrol === 'stop' || confirm(el.textContent.trim() + ' 할까요?')) post(`/api/patrol/${el.dataset.patrol}`);
  }));
document.querySelectorAll('[data-vision]').forEach((el) =>
  el.addEventListener('click', () => post(`/api/vision/${el.dataset.vision}`)));
$('incidents').addEventListener('click', async (e) => {
  const id = e.target.dataset.ack;
  if (id) { e.stopPropagation(); await post(`/api/incidents/${id}/ack`); }
});
$('ackAll').addEventListener('click', () => post('/api/incidents/ack_all'));
$('estopBtn').addEventListener('click', () => {
  const on = S.guard && S.guard.estop;
  if (!on) post('/api/estop/on');                         // 비상정지는 확인 없이 즉시
  else if (confirm('비상정지를 해제할까요? (순찰은 재개 버튼으로 다시 시작)')) post('/api/estop/off');
});
$('alarmAck').addEventListener('click', async () => {
  if (S.alarmIncident) await post(`/api/incidents/${S.alarmIncident.id}/ack`);
  hideAlarm();
});
$('alarmClose').addEventListener('click', hideAlarm);
$('soundBtn').addEventListener('click', unlockSound);
document.addEventListener('visibilitychange', () => { if (!document.hidden && (!es || es.readyState === 2)) connect(); });
const tickClock = () => { $('clock').textContent = hms(new Date()); };
setInterval(tickClock, 1000);
tickClock();

reloadVideo();
connect();
