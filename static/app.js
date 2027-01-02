'use strict';

/* =========================================================================
   PE Atlas — 프론트엔드 (프레임워크 없이 동작하는 SPA)
   데이터는 수집 PC 가 10분마다 만들어 올리는 정적 JSON(data/*.json)을 읽습니다.
   ========================================================================= */

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const app = $('#app');

/* ---------------------------------------------------------------- 형식 도우미 */

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
const enc = (s) => encodeURIComponent(s);

function short(n) {
  n = Number(n) || 0;
  const a = Math.abs(n);
  if (a >= 1e9) return (n / 1e9).toFixed(2) + 'B';
  if (a >= 1e6) return (n / 1e6).toFixed(2) + 'M';
  if (a >= 1e3) return (n / 1e3).toFixed(1) + 'K';
  return String(Math.round(n));
}
const int = (n) => Math.round(Number(n) || 0).toLocaleString('ko-KR');
const gold = (n) => int(n) + 'G';

function fullDate(ms, time = true) {
  if (!ms) return '-';
  const o = { year: 'numeric', month: 'long', day: 'numeric' };
  if (time) Object.assign(o, { hour: '2-digit', minute: '2-digit' });
  return new Date(ms).toLocaleString('ko-KR', o);
}
const shortDate = (ms) => (ms ? new Date(ms).toLocaleDateString('ko-KR') : '-');

function ago(ms) {
  if (!ms) return '-';
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 60) return '방금 전';
  if (s < 3600) return Math.floor(s / 60) + '분 전';
  if (s < 86400) return Math.floor(s / 3600) + '시간 전';
  if (s < 86400 * 30) return Math.floor(s / 86400) + '일 전';
  return shortDate(ms);
}

/* 마인크래프트 색 코드(&a, §l, <#RRGGBB>, &#RRGGBB)를 HTML 로 바꾼다. */
const MC_COLORS = {
  0: '#3a3a3a', 1: '#3b3bd6', 2: '#00AA00', 3: '#00AAAA', 4: '#d33', 5: '#AA00AA', 6: '#FFAA00', 7: '#AAAAAA',
  8: '#777', 9: '#5555FF', a: '#55FF55', b: '#55FFFF', c: '#FF5555', d: '#FF55FF', e: '#FFFF55', f: '#FFFFFF',
};
function mc(text) {
  if (!text) return '';
  const re = /<#([0-9a-fA-F]{6})>|[&§]#([0-9a-fA-F]{6})|[&§]([0-9a-fk-orA-FK-OR])/g;
  let out = '', last = 0, m;
  let color = null, bold = false, italic = false, under = false, strike = false;
  const flush = (s) => {
    if (!s) return;
    const st = [];
    if (color) st.push('color:' + color);
    if (bold) st.push('font-weight:800');
    if (italic) st.push('font-style:italic');
    const deco = [under && 'underline', strike && 'line-through'].filter(Boolean).join(' ');
    if (deco) st.push('text-decoration:' + deco);
    out += st.length ? `<span style="${st.join(';')}">${esc(s)}</span>` : esc(s);
  };
  while ((m = re.exec(text))) {
    flush(text.slice(last, m.index));
    last = re.lastIndex;
    if (m[1] || m[2]) {
      color = '#' + (m[1] || m[2]);
      bold = italic = under = strike = false;
    } else {
      const c = m[3].toLowerCase();
      if (MC_COLORS[c]) { color = MC_COLORS[c]; bold = italic = under = strike = false; }
      else if (c === 'l') bold = true;
      else if (c === 'o') italic = true;
      else if (c === 'n') under = true;
      else if (c === 'm') strike = true;
      else if (c === 'r') { color = null; bold = italic = under = strike = false; }
    }
  }
  flush(text.slice(last));
  return out;
}
const mcPlain = (text) => String(text || '').replace(/<#[0-9a-fA-F]{6}>|[&§]#[0-9a-fA-F]{6}|[&§][0-9a-fk-orA-FK-OR]/g, '');

/* ---------------------------------------------------------------- 링크/아이콘 */

const lr = (n) => (n ? `<a class="lk lk-res" href="#/resident/${enc(n)}">${esc(n)}</a>` : '<span class="muted">-</span>');
const lt = (n) => (n ? `<a class="lk lk-town" href="#/town/${enc(n)}">${esc(n)}</a>` : '<span class="muted">없음</span>');
const ln = (n) => (n ? `<a class="lk lk-nation" href="#/nation/${enc(n)}">${esc(n)}</a>` : '<span class="muted">없음</span>');
const head = (name, size = 24) =>
  `<img class="head" src="https://mc-heads.net/avatar/${enc(name)}/${size * 2}" width="${size}" height="${size}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">`;
const dot = (on) => `<span class="dot${on ? ' on' : ''}" title="${on ? '접속 중' : '오프라인'}"></span>`;

function hue(str) {
  let h = 0;
  for (const ch of String(str)) h = (h * 31 + ch.codePointAt(0)) % 360;
  return h;
}
function letterAvatar(name, kind) {
  const h = kind === 'nation' ? 215 + (hue(name) % 40) : 150 + (hue(name) % 40);
  const first = [...String(name)][0] || '?';
  return `<div class="avatar" style="background:linear-gradient(135deg,hsl(${h} 45% 28%),hsl(${h + 25} 55% 20%))">${esc(first.toUpperCase())}</div>`;
}
const DEFAULT_BOARDS = ['/town set board [메세지]', '/nation set board [메세지]', '/town set board [message]', '/nation set board [message]'];
const realBoard = (b) => (b && !DEFAULT_BOARDS.includes(b.trim()) ? b : '');

function parseSpawn(s) {
  if (!s) return '-';
  const p = String(s).split(',').map((x) => x.trim());
  if (p.length < 4) return esc(s);
  return `${esc(p[0])} · ${[p[1], p[2], p[3]].map((v) => Math.round(Number(v))).join(', ')}`;
}

/* ---------------------------------------------------------------- 데이터 (정적 JSON)
   GitHub Actions 가 collect.py 로 만든 data/*.json 을 읽습니다.
   api('town?name=...') 처럼 예전 서버 API 와 같은 형태로 부를 수 있게 감쌌습니다. */

const SHARDS = { t: 64, n: 16, r: 1024 }; // collect.py 의 SHARDS 와 같아야 함

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

let dataVersion = '';
const fileCache = new Map();

async function fetchJSON(file, fresh = false) {
  const url = 'data/' + file + (fresh ? '?t=' + Date.now() : dataVersion ? '?v=' + dataVersion : '');
  let r;
  try {
    r = await fetch(url, fresh ? { cache: 'no-store' } : undefined);
  } catch {
    throw new ApiError('사이트 데이터를 불러오지 못했습니다. 네트워크를 확인해 주세요.', 0);
  }
  if (r.status === 404) throw new ApiError('아직 첫 데이터가 수집되지 않았습니다. 잠시 후 다시 열어 주세요.', 503);
  if (!r.ok) throw new ApiError('데이터를 불러오지 못했습니다 (HTTP ' + r.status + ')', r.status);
  return r.json();
}

function getJSON(file) {
  const key = file + '@' + dataVersion;
  if (!fileCache.has(key)) {
    const p = fetchJSON(file);
    fileCache.set(key, p);
    p.catch(() => fileCache.delete(key));
  }
  return fileCache.get(key);
}

/* FNV-1a 32bit. collect.py 의 shard() 와 같은 결과를 낸다. */
function shard(name, n) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(name.toLowerCase())) {
    h ^= b;
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h % n;
}

async function detail(kind, name) {
  const part = await getJSON(`${kind}/${shard(name, SHARDS[kind])}.json`);
  const d = part[name.toLowerCase()];
  if (!d) throw new ApiError(`'${name}'을(를) 찾을 수 없습니다.`, 404);
  return d;
}

// 증감(chg)은 collect.py 가 마을·국가 추이로 계산한 최근 7일 변화. 기록이 하루치도 없으면 없다.
const growBy = (i) => (r) => (r.chg?.d[i] == null ? 1e18 : -r.chg.d[i]); // 모르면 맨 뒤로
const TOWN_SORTS = {
  balance: (r) => -r.balance, members: (r) => -r.members, claims: (r) => -r.claims,
  assets: (r) => -r.assets, online: (r) => -r.online, age: (r) => r.registered || 1e18,
  grow: growBy(0), gain: growBy(1),
};
const NATION_SORTS = {
  balance: (r) => -r.balance, members: (r) => -r.members, towns: (r) => -r.towns,
  claims: (r) => -r.claims, assets: (r) => -r.assets, age: (r) => r.registered || 1e18,
  grow: growBy(0), gain: growBy(1),
};
const sortRows = (rows, fn) => rows.slice().sort((a, b) => fn(a) - fn(b));

async function searchLocal(q, per = 6) {
  const [idx, online] = await Promise.all([getJSON('search.json'), getJSON('online.json')]);
  const ol = new Set(online.players.map((p) => p.name.toLowerCase()));
  const ql = q.toLowerCase();
  const pick = (rows) => {
    const exact = [], prefix = [], contains = [];
    for (const row of rows) {
      const k = row[0].toLowerCase();
      if (k === ql) exact.push(row);
      else if (k.startsWith(ql)) prefix.push(row);
      else if (k.includes(ql)) contains.push(row);
    }
    const byLen = (a, b) => a[0].length - b[0].length;
    prefix.sort(byLen);
    contains.sort(byLen);
    return exact.concat(prefix, contains).slice(0, per);
  };
  return {
    residents: pick(idx.r).map(([name, town, nation]) => ({ name, town, nation, online: ol.has(name.toLowerCase()) })),
    towns: pick(idx.t).map(([name, nation, members]) => ({ name, nation, members })),
    nations: pick(idx.n).map(([name, members, towns]) => ({ name, members, towns })),
  };
}

/* ---------------------------------------------------------------- 관리자 데이터
 * 사이트는 공개 정적 호스팅이라 관리자 데이터(data/admin.json)는 비밀번호로 암호화되어 있다.
 * collect.py 의 encrypt_for_admin() 과 짝: PBKDF2 → HMAC-SHA256 키 흐름 XOR → zlib → JSON.
 */

const ADMIN_PW_KEY = 'pe-admin-pw';
let adminCache = null; // { ver, data }

const b64bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const concatBytes = (...arrs) => {
  const out = new Uint8Array(arrs.reduce((n, a) => n + a.length, 0));
  let o = 0;
  for (const a of arrs) { out.set(a, o); o += a.length; }
  return out;
};

async function adminDecrypt(box, password) {
  const subtle = crypto.subtle;
  if (!subtle) throw new ApiError('이 브라우저에서는 관리자 페이지를 열 수 없습니다.', 400);
  const salt = b64bytes(box.salt), nonce = b64bytes(box.nonce), ct = b64bytes(box.ct), mac = b64bytes(box.mac);
  const base = await subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = new Uint8Array(await subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: box.iter }, base, 512));
  const hmacKey = (raw) => subtle.importKey('raw', raw, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const [encKey, macKey] = await Promise.all([hmacKey(bits.slice(0, 32)), hmacKey(bits.slice(32))]);
  const want = new Uint8Array(await subtle.sign('HMAC', macKey, concatBytes(nonce, ct)));
  if (want.length !== mac.length || want.some((b, i) => b !== mac[i])) return null; // 비밀번호가 틀림
  const blocks = await Promise.all(Array.from({ length: Math.ceil(ct.length / 32) }, (_, i) => {
    const ctr = new Uint8Array(4);
    new DataView(ctr.buffer).setUint32(0, i);
    return subtle.sign('HMAC', encKey, concatBytes(nonce, ctr));
  }));
  const plain = new Uint8Array(ct.length);
  blocks.forEach((blk, i) => {
    const k = new Uint8Array(blk);
    for (let j = 0; j < 32 && i * 32 + j < ct.length; j++) plain[i * 32 + j] = ct[i * 32 + j] ^ k[j];
  });
  const text = await new Response(new Blob([plain]).stream().pipeThrough(new DecompressionStream('deflate'))).text();
  return JSON.parse(text);
}

async function loadAdminBox() {
  try {
    return await getJSON('admin.json');
  } catch (e) {
    if (e.status === 503) throw new ApiError('관리자 데이터가 아직 없습니다. PC 에 admin-password.txt 가 있는지 확인해 주세요.', 404);
    throw e;
  }
}

/* 저장된 비밀번호로 관리자 데이터를 푼다. 비밀번호가 없거나 틀리면 로그인 화면으로 보낸다. */
async function adminData() {
  if (adminCache && adminCache.ver === dataVersion) return adminCache.data;
  const pw = sessionStorage.getItem(ADMIN_PW_KEY);
  if (!pw) throw new ApiError('관리자 로그인이 필요합니다.', 401);
  const data = await adminDecrypt(await loadAdminBox(), pw);
  if (!data) {
    sessionStorage.removeItem(ADMIN_PW_KEY);
    throw new ApiError('비밀번호가 바뀌었습니다. 다시 로그인해 주세요.', 401);
  }
  adminCache = { ver: dataVersion, data };
  return data;
}

async function adminLogin(pw) {
  const data = await adminDecrypt(await loadAdminBox(), pw);
  if (!data) return false;
  sessionStorage.setItem(ADMIN_PW_KEY, pw);
  adminCache = { ver: dataVersion, data };
  return true;
}

function adminLogout() {
  sessionStorage.removeItem(ADMIN_PW_KEY);
  adminCache = null;
  navigate('#/admin');
}

async function api(path) {
  const i = path.indexOf('?');
  const p = i < 0 ? path : path.slice(0, i);
  const q = new URLSearchParams(i < 0 ? '' : path.slice(i + 1));
  const num0 = (k, d) => Math.max(0, parseInt(q.get(k), 10) || d);
  switch (p) {
    case 'status': {
      const s = await fetchJSON('status.json', true);
      dataVersion = String(s.fetchedAt || '');
      return s;
    }
    case 'summary':
      return getJSON('summary.json');
    case 'history': {
      const r = q.get('range');
      return getJSON(`history-${['24h', '7d', '30d', '1y'].includes(r) ? r : '24h'}.json`);
    }
    case 'events': {
      const all = (await getJSON('events.json')).events;
      const types = (q.get('types') || '').split(',').filter(Boolean);
      const name = (q.get('q') || '').trim().toLowerCase();
      let list = types.length ? all.filter((e) => types.includes(e.type)) : all;
      if (name) list = list.filter((e) => eventNames(e).some((n) => n.toLowerCase().includes(name)));
      const off = num0('offset', 0), lim = num0('limit', 30);
      return { events: list.slice(off, off + lim), total: list.length, all: all.length };
    }
    case 'rankings': {
      const kind = q.get('kind'), sort = q.get('sort') || 'balance';
      const off = num0('offset', 0), lim = num0('limit', 50);
      let rows, hasChg = false;
      if (kind === 'town' || kind === 'nation') {
        const all = (await getJSON(kind === 'town' ? 'towns.json' : 'nations.json')).rows;
        const sorts = kind === 'town' ? TOWN_SORTS : NATION_SORTS;
        hasChg = all.some((r) => r.chg);
        rows = sortRows(all, sorts[sort] || sorts.balance);
      } else rows = (await getJSON('rank-residents.json')).items;
      return { total: rows.length, items: rows.slice(off, off + lim), hasChg };
    }
    case 'online':
      return getJSON('online.json');
    case 'search':
      return searchLocal(q.get('q') || '');
    case 'town':
      return detail('t', q.get('name') || '');
    case 'nation':
      return detail('n', q.get('name') || '');
    case 'resident':
      return detail('r', q.get('name') || '');
    case 'alliances':
      return adminData();
    case 'alliance': {
      const want = (q.get('name') || '').toLowerCase();
      const a = (await adminData()).rows.find((x) => x.name.toLowerCase() === want);
      if (!a) throw new ApiError('동맹체를 찾을 수 없습니다.', 404);
      return a;
    }
  }
  throw new ApiError('알 수 없는 데이터 경로입니다.', 404);
}

/* ---------------------------------------------------------------- 토스트 */

let toastTimer;
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 2800);
}

/* ---------------------------------------------------------------- 활동 기록 */

const EVENT_DEFS = {
  resident_new: (e) => ['신규 주민', 'tag-green', e.tw ? `${lt(e.tw[0])}에서 시작` : '서버에 처음 등록'],
  town_join: (e) => ['마을 가입', 'tag-green', lt(e.to)],
  town_leave: (e) => ['마을 탈퇴', 'tag-red', lt(e.from)],
  town_move: (e) => ['마을 이동', 'tag-blue', `${lt(e.from)}<span class="arrow">→</span>${lt(e.to)}`],
  nation_join: (e) => ['국가 가입', 'tag-green', ln(e.to)],
  nation_leave: (e) => ['국가 탈퇴', 'tag-red', ln(e.from)],
  nation_move: (e) => ['국가 이동', 'tag-blue', `${ln(e.from)}<span class="arrow">→</span>${ln(e.to)}`],
  town_rank: (e) => ['마을 랭크', 'tag-purple', e.v ? esc(e.v) : '<span class="muted">랭크 해제</span>'],
  nation_rank: (e) => ['국가 랭크', 'tag-purple', e.v ? esc(e.v) : '<span class="muted">랭크 해제</span>'],
  title: (e) => ['칭호 변경', 'tag-yellow', [mc(e.v), mc(e.v2)].filter(Boolean).join(' · ') || '<span class="muted">칭호 제거</span>'],
  town_new: (e) => ['마을 설립', 'tag-green', `${lt(e.tw?.[0])}${e.na ? ` <span class="muted">(${esc(e.na[0])})</span>` : ''}`],
  town_gone: () => ['마을 해체', 'tag-red', ''],
  town_mayor: (e) => ['시장 변경', 'tag-blue', `${lr(e.from)}<span class="arrow">→</span>${lr(e.to)}`],
  town_nation: (e) => ['국가 변경', 'tag-blue', `${ln(e.from)}<span class="arrow">→</span>${ln(e.to)}`],
  nation_new: (e) => ['국가 설립', 'tag-green', ln(e.na?.[0])],
  nation_gone: () => ['국가 해체', 'tag-red', ''],
  nation_leader: (e) => ['지도자 변경', 'tag-blue', `${lr(e.from)}<span class="arrow">→</span>${lr(e.to)}`],
  nation_ally: (e) => ['동맹 체결', 'tag-green', `<span class="arrow">↔</span>${ln(e.na?.[1])}`],
  nation_unally: (e) => ['동맹 해제', 'tag-red', `<span class="arrow">↔</span>${ln(e.na?.[1])}`],
  nation_enemy: (e) => ['적대 선언', 'tag-red', `<span class="arrow">→</span>${ln(e.na?.[1])}`],
  nation_unenemy: (e) => ['적대 해제', 'tag-blue', `<span class="arrow">→</span>${ln(e.na?.[1])}`],
  resident_rename: (e) => ['이름 변경', 'tag-yellow', `<span class="muted">${esc(e.from)}</span><span class="arrow">→</span>${lr(e.to)}`],
  town_rename: (e) => ['마을 이름 변경', 'tag-yellow', `<span class="muted">${esc(e.from)}</span><span class="arrow">→</span>${lt(e.to)}`],
  nation_rename: (e) => ['국가 이름 변경', 'tag-yellow', `<span class="muted">${esc(e.from)}</span><span class="arrow">→</span>${ln(e.to)}`],
};

function eventSubject(e) {
  if (e.r) return `${head(e.r, 22)}${lr(e.r)}`;
  if (e.type === 'town_gone') return `<span>${esc(e.tw?.[0])}</span>`;
  if (e.type === 'nation_gone') return `<span>${esc(e.na?.[0])}</span>`;
  if (e.type.startsWith('town_')) return lt(e.tw?.[0]);
  return ln(e.na?.[0]);
}

function eventRow(e) {
  const def = EVENT_DEFS[e.type];
  if (!def) return '';
  const [label, cls, detail] = def(e);
  return `<div class="ev">
    <div class="ev-sub">${eventSubject(e)}</div>
    <span class="tag ${cls}">${label}</span>
    <div class="ev-detail">${detail}</div>
    <time datetime="${new Date(e.t).toISOString()}" title="${esc(fullDate(e.t))}">${ago(e.t)}</time>
  </div>`;
}

function eventList(events, emptyMsg) {
  if (!events || !events.length) {
    return `<div class="empty">${emptyMsg || `아직 기록된 활동이 없습니다.<br><span class="muted">${intervalMin()}분마다 데이터를 비교해 변화를 기록합니다.</span>`}</div>`;
  }
  return `<div class="ev-list">${events.map(eventRow).join('')}</div>`;
}

/* 활동에 나오는 주민·마을·국가 이름(이름 검색용). 칭호 같은 값은 뺀다. */
const eventNames = (e) => [e.r, e.from, e.to, ...(e.tw || []), ...(e.na || [])].filter((x) => typeof x === 'string' && x);

const dayKey = (ms) => { const d = new Date(ms); return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate(); };
function dayLabel(ms) {
  const k = dayKey(ms), now = Date.now();
  const base = new Date(ms).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' });
  return k === dayKey(now) ? `오늘 · ${base}` : k === dayKey(now - 86400000) ? `어제 · ${base}` : base;
}
/* 날짜가 바뀔 때마다 머리줄을 넣는다. prevKey 는 앞서 그린 마지막 활동의 날짜(더 보기로 이어 붙일 때). */
function eventRowsByDay(events, prevKey = null) {
  let html = '', key = prevKey;
  for (const e of events) {
    const k = dayKey(e.t);
    if (k !== key) { html += `<div class="ev-day">${esc(dayLabel(e.t))}</div>`; key = k; }
    html += eventRow(e);
  }
  return { html, key };
}

/* 최근 7일 가입/탈퇴 막대 그래프 */
function flowChart(events, isJoin, isLeave) {
  const days = [];
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  for (let i = 6; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(d.getDate() - i);
    days.push({ start: d.getTime(), join: 0, leave: 0, label: `${d.getMonth() + 1}. ${d.getDate()}.` });
  }
  const first = days[0].start;
  for (const e of events) {
    if (e.t < first) continue;
    const idx = Math.min(6, Math.floor((e.t - first) / 86400000));
    if (isJoin(e)) days[idx].join++;
    if (isLeave(e)) days[idx].leave++;
  }
  const max = Math.max(4, ...days.map((d) => Math.max(d.join, d.leave)));
  const W = 560, H = 190, L = 30, R = 8, T = 10, B = 26;
  const cw = (W - L - R) / 7, bw = Math.min(18, cw / 3.2);
  const Y = (v) => T + (1 - v / max) * (H - T - B);
  let g = '';
  for (let i = 0; i <= 4; i++) {
    const v = Math.round((max * i) / 4);
    g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
  }
  let bars = '';
  days.forEach((d, i) => {
    const cx = L + cw * i + cw / 2;
    bars += `<rect x="${cx - bw - 1}" y="${Y(d.join)}" width="${bw}" height="${H - B - Y(d.join)}" rx="3" fill="var(--green)"><title>${d.label} 가입 ${d.join}</title></rect>`;
    bars += `<rect x="${cx + 1}" y="${Y(d.leave)}" width="${bw}" height="${H - B - Y(d.leave)}" rx="3" fill="var(--red)"><title>${d.label} 탈퇴 ${d.leave}</title></rect>`;
    g += `<text x="${cx}" y="${H - 8}" text-anchor="middle">${d.label}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="최근 7일 가입 탈퇴 추이"><g class="axis">${g}</g>${bars}</svg>`;
}

/* ---------------------------------------------------------------- 경제 차트 */

const SERIES = {
  total: { label: '서버 총 현금', color: '#8b6dff', fmt: short, full: gold },
  res: { label: '주민 보유 현금', color: '#3ec6ff', fmt: short, full: gold },
  online: { label: '접속자 수', color: '#34d399', int: true, fmt: (v) => int(v), full: (v) => int(v) + '명' },
  residents: { label: '주민 수', color: '#fbbf24', int: true, fmt: (v) => int(v), full: (v) => int(v) + '명' },
};

const SERVER_RANGES = [['24h', '24시간'], ['7d', '7일'], ['30d', '30일'], ['1y', '1년']];
const RANGE_MS = { '24h': 864e5, '7d': 7 * 864e5, '30d': 30 * 864e5, '1y': 365 * 864e5 };

/* 기간·지표 버튼이 달린 선 차트 카드. ranges: [[키, 이름]], series: {키: {label, color, fmt, full}} */
function chartCard(id, title, sub, ranges, series, extra = '') {
  return `<section class="card chart-card" id="${id}">
    <div class="card-head">
      <div><h2 class="card-title">${title}</h2><div class="card-sub">${sub}</div></div>
      <div class="chart-tools">
        <div class="seg" role="group" aria-label="기간">
          ${ranges.map(([k, l], i) => `<button data-range="${k}" class="${i ? '' : 'on'}">${l}</button>`).join('')}
        </div>
        <div class="seg" role="group" aria-label="지표">
          ${Object.entries(series).map(([k, s], i) => `<button data-series="${k}" class="${i ? '' : 'on'}">${s.label}</button>`).join('')}
        </div>
      </div>
    </div>
    ${extra}
    <div class="chart-box"></div>
  </section>`;
}

let cleanups = [];
function onCleanup(fn) { cleanups.push(fn); }

/* 1·2·5 단위로 떨어지는 세로축 눈금 간격. 사람 수처럼 정수인 지표는 1 보다 잘게 나누지 않는다. */
function niceStep(raw, integer) {
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
  return integer ? Math.max(1, Math.round(step)) : step;
}

/* cfg: { series, load: async (기간 키) => [{t, 지표...}], note: 기록이 부족할 때 덧붙일 설명 } */
function mountLineChart(root, cfg) {
  const box = $('.chart-box', root);
  const tip = $('#chart-tip');
  let range = $('[data-range].on', root)?.dataset.range, series = Object.keys(cfg.series)[0];
  let data = [], zoom = null, seq = 0, loading = true;

  const setOn = (attr, btn) => $$(`[${attr}]`, root).forEach((b) => b.classList.toggle('on', b === btn));
  $$('[data-range]', root).forEach((b) => (b.onclick = () => { range = b.dataset.range; setOn('data-range', b); load(); }));
  $$('[data-series]', root).forEach((b) => (b.onclick = () => { series = b.dataset.series; setOn('data-series', b); draw(); }));

  async function load() {
    const my = ++seq;
    loading = true;
    box.innerHTML = '<div class="chart-empty"><div class="loader"></div></div>';
    let pts = [];
    try {
      pts = await cfg.load(range);
    } catch {
      pts = [];
    }
    if (my !== seq) return;
    data = pts || [];
    zoom = null;
    loading = false;
    draw();
  }

  function timeLabel(t, span) {
    const d = new Date(t);
    const p = (n) => String(n).padStart(2, '0');
    if (span <= 2 * 86400000) return `${p(d.getHours())}:${p(d.getMinutes())}`;
    if (span <= 90 * 86400000) return `${d.getMonth() + 1}/${d.getDate()}`;
    return `${String(d.getFullYear()).slice(2)}.${p(d.getMonth() + 1)}`;
  }

  function draw() {
    tip.hidden = true;
    const s = cfg.series[series];
    let pts = data.filter((p) => p[series] != null);
    if (zoom) pts = pts.filter((p) => p.t >= zoom[0] && p.t <= zoom[1]);
    if (pts.length < 2) {
      box.innerHTML = `<div class="chart-empty"><div>
        ${zoom ? '이 구간에는 데이터가 부족합니다.' : '아직 차트에 그릴 기록이 부족합니다.'}<br>
        <span class="muted">${cfg.note || ''}</span>
        ${zoom ? '<br><button class="btn" data-reset style="margin-top:10px">확대 초기화</button>' : ''}
      </div></div>`;
      const rb = $('[data-reset]', box);
      if (rb) rb.onclick = () => { zoom = null; draw(); };
      return;
    }
    const W = box.clientWidth, H = box.clientHeight;
    const m = { l: 62, r: 12, t: 12, b: 26 };
    if (W - m.l - m.r < 20 || H - m.t - m.b < 20) return; // 아직 크기가 없으면 ResizeObserver 가 다시 그린다
    const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
    const vals = pts.map((p) => p[series]);
    let v0 = Math.min(...vals), v1 = Math.max(...vals);
    if (v0 === v1) { const d = Math.abs(v0) * 0.01 || 1; v0 -= d; v1 += d; }
    const pad = (v1 - v0) * 0.08;
    v0 = Math.max(0, v0 - pad); // 모든 지표가 0 이상
    v1 += pad;
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const X = (t) => m.l + ((t - t0) / (t1 - t0)) * iw;
    const Y = (v) => m.t + (1 - (v - v0) / (v1 - v0)) * ih;

    let axis = '';
    const step = niceStep((v1 - v0) / 4, s.int);
    for (let v = Math.ceil(v0 / step) * step; v <= v1 + step * 1e-6; v += step) {
      const y = Y(v).toFixed(1);
      axis += `<line x1="${m.l}" x2="${W - m.r}" y1="${y}" y2="${y}"/><text x="${m.l - 8}" y="${+y + 4}" text-anchor="end">${s.fmt(v)}</text>`;
    }
    const nx = Math.max(2, Math.min(8, Math.floor(iw / 110)));
    for (let i = 0; i < nx; i++) {
      const t = t0 + ((t1 - t0) * i) / (nx - 1);
      const anchor = i === 0 ? 'start' : i === nx - 1 ? 'end' : 'middle';
      axis += `<text x="${X(t).toFixed(1)}" y="${H - 6}" text-anchor="${anchor}">${timeLabel(t, t1 - t0)}</text>`;
    }
    const line = pts.map((p, i) => `${i ? 'L' : 'M'}${X(p.t).toFixed(1)},${Y(p[series]).toFixed(1)}`).join('');
    const area = `${line}L${X(t1).toFixed(1)},${m.t + ih}L${X(t0).toFixed(1)},${m.t + ih}Z`;
    const gid = `fill-${root.id || 'chart'}`;

    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${s.label} 추이">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${s.color}" stop-opacity=".32"/><stop offset="1" stop-color="${s.color}" stop-opacity="0"/>
      </linearGradient></defs>
      <g class="axis">${axis}</g>
      <path d="${area}" fill="url(#${gid})"/>
      <path d="${line}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="xh" y1="${m.t}" y2="${m.t + ih}" stroke="#55556a" stroke-dasharray="3 3" visibility="hidden"/>
      <circle class="pt" r="4.5" fill="${s.color}" stroke="#050713" stroke-width="2" visibility="hidden"/>
      <rect class="sel" y="${m.t}" height="${ih}" fill="rgba(124,92,255,.16)" stroke="rgba(124,92,255,.6)" visibility="hidden"/>
      <rect class="hit" x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent" style="cursor:crosshair;touch-action:pan-y"/>
    </svg>${zoom ? '<button class="btn chart-reset" data-reset>확대 초기화</button>' : ''}`;

    const svg = $('svg', box), hit = $('.hit', svg), xh = $('.xh', svg), pt = $('.pt', svg), sel = $('.sel', svg);
    const rb = $('[data-reset]', box);
    if (rb) rb.onclick = () => { zoom = null; draw(); };
    const localX = (ev) => Math.max(m.l, Math.min(W - m.r, ev.clientX - svg.getBoundingClientRect().left));
    const tAt = (x) => t0 + ((x - m.l) / iw) * (t1 - t0);
    let dragX = null;

    function nearest(t) {
      let lo = 0, hi = pts.length - 1;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (pts[mid].t < t) lo = mid; else hi = mid;
      }
      return t - pts[lo].t < pts[hi].t - t ? pts[lo] : pts[hi];
    }
    hit.addEventListener('pointermove', (ev) => {
      const x = localX(ev);
      const p = nearest(tAt(x));
      const px = X(p.t), py = Y(p[series]);
      xh.setAttribute('x1', px); xh.setAttribute('x2', px); xh.setAttribute('visibility', 'visible');
      pt.setAttribute('cx', px); pt.setAttribute('cy', py); pt.setAttribute('visibility', 'visible');
      tip.innerHTML = `<div class="muted">${esc(fullDate(p.t))}</div><div>${s.label} <b>${esc(s.full(p[series]))}</b></div>`;
      tip.hidden = false;
      const tw = tip.offsetWidth;
      const left = ev.clientX + 16 + tw > window.innerWidth ? ev.clientX - tw - 16 : ev.clientX + 16;
      tip.style.left = left + 'px';
      tip.style.top = ev.clientY - 14 + 'px';
      if (dragX !== null) {
        const a = Math.min(dragX, x), b = Math.max(dragX, x);
        sel.setAttribute('x', a); sel.setAttribute('width', b - a); sel.setAttribute('visibility', 'visible');
      }
    });
    hit.addEventListener('pointerleave', () => {
      if (dragX !== null) return;
      tip.hidden = true;
      xh.setAttribute('visibility', 'hidden');
      pt.setAttribute('visibility', 'hidden');
    });
    hit.addEventListener('pointerdown', (ev) => {
      if (ev.pointerType !== 'mouse' || ev.button !== 0) return;
      dragX = localX(ev);
      hit.setPointerCapture(ev.pointerId);
    });
    hit.addEventListener('pointerup', (ev) => {
      if (dragX === null) return;
      const x = localX(ev);
      const a = Math.min(dragX, x), b = Math.max(dragX, x);
      dragX = null;
      sel.setAttribute('visibility', 'hidden');
      if (b - a > 8) { zoom = [tAt(a), tAt(b)]; draw(); }
    });
    hit.addEventListener('dblclick', () => { if (zoom) { zoom = null; draw(); } });
  }

  let raf = 0;
  const ro = new ResizeObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => !loading && draw()); });
  ro.observe(box);
  onCleanup(() => { ro.disconnect(); tip.hidden = true; });
  load();
}

/* 서버 경제 차트(대시보드) */
function mountChart(root) {
  mountLineChart(root, {
    series: SERIES,
    load: (r) => api('history?range=' + r).then((d) => d.points || []),
    note: `${intervalMin()}분마다 한 포인트씩 기록합니다. 두 번째 기록부터 선이 그려집니다.`,
  });
}

/* 마을·국가 성장 추이. collect.py 의 trends.py 가 한 시간마다 남긴 [[t, 주민, 금고, 클레임(, 마을 수)], ...] */
const TREND_RANGES = [['7d', '7일'], ['30d', '30일'], ['all', '전체']];
const countFmt = (unit) => ({ int: true, fmt: (v) => int(v), full: (v) => int(v) + unit });
const TREND_SERIES = {
  nation: {
    members: { label: '주민 수', color: '#fbbf24', ...countFmt('명') },
    balance: { label: '국고', color: '#8b6dff', fmt: short, full: gold },
    claims: { label: '클레임', color: '#34d399', ...countFmt(' 청크') },
    towns: { label: '마을 수', color: '#3ec6ff', ...countFmt('개') },
  },
  town: {
    members: { label: '주민 수', color: '#fbbf24', ...countFmt('명') },
    balance: { label: '금고', color: '#8b6dff', fmt: short, full: gold },
    claims: { label: '클레임', color: '#34d399', ...countFmt(' 청크') },
  },
};
function trendPoints(raw, kind) {
  const keys = Object.keys(TREND_SERIES[kind]);
  return (raw || []).map((p) => {
    const o = { t: p[0] };
    keys.forEach((k, i) => (o[k] = p[i + 1]));
    return o;
  });
}
/* 최근 7일(기록이 짧으면 처음부터)의 변화. 하루치 기록도 없으면 null. */
function trendChange(pts) {
  if (pts.length < 2) return null;
  const last = pts[pts.length - 1];
  const from = pts.find((p) => p.t >= last.t - 7 * 864e5) || pts[0];
  if (last.t - from.t < 23 * 3600e3) return null;
  const d = {};
  for (const k of Object.keys(last)) {
    if (k === 't') continue;
    // 그때 값을 모르면 하루 반 안의 다음 값을 쓴다(trends.py 의 change 와 같은 규칙)
    const b = pts.find((p) => p.t >= from.t && p[k] != null);
    d[k] = last[k] != null && b && b.t - from.t <= 36 * 3600e3 && last.t - b.t >= 23 * 3600e3 ? last[k] - b[k] : null;
  }
  return { days: Math.round((last.t - from.t) / 864e5), d };
}
const signed = (v, fmt = int) => (v > 0 ? '+' : v < 0 ? '-' : '±') + fmt(Math.abs(v));
const deltaSpan = (v, fmt = int) => (v == null ? '<span class="muted">-</span>' : `<span class="delta ${v > 0 ? 'up' : v < 0 ? 'down' : 'flat'}">${signed(v, fmt)}</span>`);

function trendCard(kind, raw) {
  const pts = trendPoints(raw, kind);
  const series = TREND_SERIES[kind];
  const chg = trendChange(pts);
  const chips = chg
    ? `<div class="trend-chg"><span class="muted">최근 ${chg.days}일</span>${Object.entries(series)
      .map(([k, s]) => `<span>${s.label} ${deltaSpan(chg.d[k], k === 'balance' ? short : int)}</span>`).join('')}</div>`
    : '';
  const since = pts.length > 1 ? `${fullDate(pts[0].t)}부터 · ` : '';
  return chartCard('trend', kind === 'nation' ? '국가 성장 추이' : '마을 성장 추이', `${since}한 시간마다 기록합니다`, TREND_RANGES, series, chips);
}
function mountTrend(kind, raw) {
  const root = $('#trend');
  if (!root) return;
  const pts = trendPoints(raw, kind);
  mountLineChart(root, {
    series: TREND_SERIES[kind],
    load: async (r) => (RANGE_MS[r] ? pts.filter((p) => p.t >= Date.now() - RANGE_MS[r]) : pts),
    note: '추이는 한 시간마다 기록합니다. 기록이 쌓이면 선이 그려집니다.',
  });
}

/* ---------------------------------------------------------------- 공통 조각 */

function stat(icon, label, value, title, sub, delta = '') {
  return `<div class="stat">
    <div class="stat-label"><span aria-hidden="true">${icon}</span>${label}</div>
    <div class="stat-value num" title="${esc(title || '')}">${value}</div>
    ${delta}
    ${sub ? `<div class="stat-sub">${sub}</div>` : ''}
  </div>`;
}
/* 지표 카드 아래 '▲ 123명 24시간' 같은 변화 줄. base 를 주면 백분율도 붙인다. */
function statDelta(v, fmt, label, base) {
  if (v == null) return '';
  const cls = v > 0 ? 'up' : v < 0 ? 'down' : 'flat';
  const pct = base ? ` (${v < 0 ? '-' : '+'}${Math.abs((v / base) * 100).toFixed(2)}%)` : '';
  const txt = v ? `${v > 0 ? '▲' : '▼'} ${fmt(Math.abs(v))}${pct}` : '변화 없음';
  return `<div class="stat-delta"><span class="delta ${cls}">${txt}</span><span class="muted">${label}</span></div>`;
}
const intervalMin = () => Math.round((statusCache?.interval || 600) / 60);
function fact(k, v) {
  return `<div><div class="fact-k">${k}</div><div class="fact-v">${v}</div></div>`;
}
function kv(k, v) {
  return `<div class="kv"><span class="k">${k}</span><span class="v">${v}</span></div>`;
}
function box(k, v, cls = '') {
  return `<div class="box"><div class="box-k">${k}</div><div class="box-v ${cls}">${v}</div></div>`;
}
function rankRows(items, nameFn, valFn) {
  if (!items.length) return '<div class="empty">데이터가 없습니다.</div>';
  return `<div class="rank-list">${items
    .map((it, i) => `<div class="rank-row"><span class="rank-no${i < 3 ? ' top' : ''}">${i + 1}</span>${nameFn(it)}<span class="rank-val">${valFn(it)}</span></div>`)
    .join('')}</div>`;
}

function wireFilter(inputSel, itemSel) {
  const input = $(inputSel);
  if (!input) return;
  input.oninput = () => {
    const q = input.value.trim().toLowerCase();
    $$(itemSel).forEach((el) => (el.style.display = !q || el.dataset.name.includes(q) ? '' : 'none'));
  };
}

/* ---------------------------------------------------------------- 페이지: 대시보드 */

let statusCache = null;

async function pageDashboard() {
  const [s, ev, rich, towns, nations, h24] = await Promise.all([
    api('summary'),
    api('events?limit=20'),
    api('rankings?kind=resident&limit=10'),
    api('rankings?kind=town&sort=members&limit=10'),
    api('rankings?kind=nation&sort=members&limit=8'),
    api('history?range=24h').catch(() => ({ points: [] })),
  ]);
  const interval = intervalMin();
  // 최근 24시간 변화와 최고 접속(기록이 6시간도 안 되면 변화는 보이지 않는다)
  const pts = h24.points || [];
  const first = pts[0], last = pts[pts.length - 1];
  const span = first && last ? last.t - first.t : 0;
  const d24 = (k) => (span > 6 * 3600e3 && first[k] != null && last[k] != null ? last[k] - first[k] : null);
  const spanLabel = span > 20 * 3600e3 ? '24시간' : `${Math.round(span / 3600e3)}시간`;
  const peak = pts.reduce((m, p) => (p.online != null && (!m || p.online > m.online) ? p : m), null);
  const html = `
  <section class="hero">
    <div class="hero-kicker">PlanetEarth 서버 지도책</div>
    <h1>PE <span class="grad">Atlas</span></h1>
    <p>서버의 주민, 마을, 국가, 경제 흐름을 한곳에서 봅니다.</p>
  </section>

  <div class="section-label">서버 현황</div>
  <div class="grid g4">
    ${stat('👤', '플레이어', short(s.residents), int(s.residents) + '명',
      `<span class="dot on"></span> 현재 접속 <b>${int(s.online)}</b>명${peak ? ` · 최고 <span title="${esc(fullDate(peak.t))}">${int(peak.online)}</span>명` : ''}`,
      statDelta(d24('residents'), (v) => int(v) + '명', spanLabel))}
    ${stat('🏘️', '마을', int(s.towns), int(s.towns) + '개', `무소속 주민 ${short(s.townless)}명`)}
    ${stat('🏛️', '국가', int(s.nations), int(s.nations) + '개', `총 클레임 ${int(s.claims)} 청크`)}
    ${stat('💰', '서버 총 현금', short(s.totalCash), gold(s.totalCash), `주민 ${short(s.residentCash)} · 마을 ${short(s.townCash)} · 국가 ${short(s.nationCash)}`,
      statDelta(d24('total'), short, spanLabel, first?.total))}
  </div>

  <div class="section-label">주민 경제 지표 (개인 기준)</div>
  <div class="grid g3">
    ${stat('📊', '평균 잔고', short(s.avgBalance), gold(s.avgBalance), '전체 주민 기준')}
    ${stat('⚖️', '중앙값 잔고', short(s.medianBalance), gold(s.medianBalance), '주민 절반이 이보다 적게 보유')}
    ${stat('📈', '최대 잔고', short(s.maxBalance), gold(s.maxBalance), s.richest ? `1위 ${lr(s.richest)}` : '')}
  </div>

  ${chartCard('econ', '서버 경제 차트', '차트 영역을 드래그하면 확대, 더블클릭하면 원래대로 돌아갑니다.', SERVER_RANGES, SERIES)}

  <div class="split">
    <section class="card">
      <div class="card-head">
        <div><h2 class="card-title">최근 활동</h2><div class="card-sub">${interval}분마다 스냅샷을 비교해 기록합니다</div></div>
        <a class="pill" href="#/activity">전체 보기 →</a>
      </div>
      ${eventList(ev.events)}
    </section>
    <div class="stack">
      <section class="card">
        <div class="card-head"><h2 class="card-title">부자 순위</h2><a class="pill" href="#/rankings?kind=resident">더 보기 →</a></div>
        ${rankRows(rich.items, (r) => `${head(r.name, 22)}<span class="rank-name">${lr(r.name)}</span>`, (r) => gold(r.balance))}
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">큰 마을</h2><a class="pill" href="#/rankings?kind=town&sort=members">더 보기 →</a></div>
        ${rankRows(towns.items, (t) => `<span class="rank-name">${lt(t.name)}</span>`, (t) => `${int(t.members)}명`)}
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">큰 국가</h2><a class="pill" href="#/rankings?kind=nation&sort=members">더 보기 →</a></div>
        ${rankRows(nations.items, (n) => `<span class="rank-name">${ln(n.name)}</span>`, (n) => `${int(n.members)}명 · ${n.towns}마을`)}
      </section>
    </div>
  </div>`;
  return { html, title: '대시보드', mount: () => mountChart($('#econ')) };
}

/* ---------------------------------------------------------------- 페이지: 순위 */

const RANK_KINDS = {
  resident: { label: '주민', sorts: { balance: '잔고' } },
  town: { label: '마을', sorts: { balance: '금고', assets: '총 자산', members: '주민 수', online: '접속 중', claims: '클레임', age: '오래된 순', grow: '주민 증가', gain: '금고 증가' } },
  nation: { label: '국가', sorts: { balance: '국고', assets: '총 자산', members: '주민 수', towns: '마을 수', claims: '클레임', age: '오래된 순', grow: '주민 증가', gain: '국고 증가' } },
};
const GROW_SORTS = ['grow', 'gain'];
const PAGE = 50;

async function pageRankings() {
  const p = currentRoute().query;
  const kind = RANK_KINDS[p.get('kind')] ? p.get('kind') : 'resident';
  const sorts = RANK_KINDS[kind].sorts;
  let sort = sorts[p.get('sort')] ? p.get('sort') : 'balance';
  const page = Math.max(1, parseInt(p.get('page'), 10) || 1);
  let d = await api(`rankings?kind=${kind}&sort=${sort}&offset=${(page - 1) * PAGE}&limit=${PAGE}`);
  if (!d.hasChg && GROW_SORTS.includes(sort)) { sort = 'balance'; d = await api(`rankings?kind=${kind}&offset=${(page - 1) * PAGE}&limit=${PAGE}`); }
  // 값 아래 작은 증감(최근 7일)과 증가 정렬은 추이 기록이 하루치 이상 쌓인 뒤에 보인다. i: chg.d 의 자리
  const chg = (r, i, fmt = int) => (r.chg?.d[i] ? `<div class="chg-sub" title="${esc(fullDate(r.chg.since))}부터">${deltaSpan(r.chg.d[i], fmt)}</div>` : '');
  // 좁은 화면에서는 이름·주민·금고와 지금 정렬 기준인 열만 보인다
  const sm = (k) => (k === sort ? '' : ' hide-sm');
  const smBal = sort === 'age' || sort === 'assets' || (kind === 'nation' && sort === 'claims') ? ' hide-sm' : ''; // 정렬 기준 열 자리를 낸다
  const ageHead = sort === 'age' ? '<th class="r">설립일</th>' : '';
  const age = (r) => (sort === 'age' ? `<td class="r num">${shortDate(r.registered)}</td>` : '');
  const pages = Math.max(1, Math.ceil(d.total / PAGE));
  const link = (k, s, pg) => `#/rankings?kind=${k}${s && s !== 'balance' ? `&sort=${s}` : ''}${pg > 1 ? `&page=${pg}` : ''}`;
  const n0 = (page - 1) * PAGE;

  let thead, rows;
  if (kind === 'resident') {
    thead = '<th>#</th><th>주민</th><th class="hide-sm">마을</th><th class="hide-sm">국가</th><th class="r">잔고</th>';
    rows = d.items.map((r, i) => `<tr><td class="num muted">${n0 + i + 1}</td>
      <td><div class="cell-name">${dot(r.online)}${head(r.name, 20)}${lr(r.name)}</div>${r.town ? `<div class="only-sm cell-sub">${lt(r.town)}</div>` : ''}</td>
      <td class="hide-sm">${lt(r.town)}</td><td class="hide-sm">${ln(r.nation)}</td><td class="r num">${gold(r.balance)}</td></tr>`);
  } else if (kind === 'town') {
    thead = `<th>#</th><th>마을</th><th class="hide-sm">국가</th><th class="hide-sm">시장</th><th class="r">주민</th><th class="r${sm('online')}">접속</th><th class="r${sm('claims')}">클레임</th><th class="r${smBal}">금고</th><th class="r${sm('assets')}">총 자산</th>${ageHead}`;
    rows = d.items.map((t, i) => `<tr><td class="num muted">${n0 + i + 1}</td>
      <td>${lt(t.name)}</td><td class="hide-sm">${ln(t.nation)}</td><td class="hide-sm">${lr(t.mayor)}</td>
      <td class="r num">${int(t.members)}${chg(t, 0)}</td><td class="r num${sm('online')}">${int(t.online)}</td><td class="r num${sm('claims')}">${int(t.claims)}${chg(t, 2)}</td>
      <td class="r num${smBal}">${gold(t.balance)}${chg(t, 1, short)}</td><td class="r num${sm('assets')}">${gold(t.assets)}</td>${age(t)}</tr>`);
  } else {
    thead = `<th>#</th><th>국가</th><th class="hide-sm">지도자</th><th class="hide-sm">수도</th><th class="r${sm('towns')}">마을</th><th class="r">주민</th><th class="r${sm('claims')}">클레임</th><th class="r${smBal}">국고</th><th class="r${sm('assets')}">총 자산</th>${ageHead}`;
    rows = d.items.map((n, i) => `<tr><td class="num muted">${n0 + i + 1}</td>
      <td>${ln(n.name)}</td><td class="hide-sm">${lr(n.leader)}</td><td class="hide-sm">${lt(n.capital)}</td>
      <td class="r num${sm('towns')}">${int(n.towns)}${chg(n, 3)}</td><td class="r num">${int(n.members)}${chg(n, 0)}</td><td class="r num${sm('claims')}">${int(n.claims)}${chg(n, 2)}</td>
      <td class="r num${smBal}">${gold(n.balance)}${chg(n, 1, short)}</td><td class="r num${sm('assets')}">${gold(n.assets)}</td>${age(n)}</tr>`);
  }

  const html = `
  <section class="hero"><h1>순위</h1><p>총 자산은 금고에 소속 주민(국가는 소속 마을 포함)의 잔고를 더한 값입니다.${kind === 'resident' ? ' 주민 순위는 상위 1,000명까지 보여줍니다.' : d.hasChg ? ' 값 아래 숫자는 최근 7일(기록이 그보다 짧으면 기록 시작부터) 변화입니다.' : ''}</p></section>
  <div class="card" style="margin-top:22px">
    <div class="card-head">
      <div class="tabs">${Object.entries(RANK_KINDS).map(([k, v]) => `<a href="${link(k)}" class="${k === kind ? 'on' : ''}">${v.label}</a>`).join('')}</div>
      <div class="seg">${Object.entries(sorts).filter(([k]) => d.hasChg || !GROW_SORTS.includes(k)).map(([k, v]) => `<button data-href="${link(kind, k)}" class="${k === sort ? 'on' : ''}">${v}</button>`).join('')}</div>
    </div>
    <div class="table-wrap"><table class="tbl rank-tbl${kind === 'resident' ? '' : ' wrap-name'}"><thead><tr>${thead}</tr></thead><tbody>${rows.join('')}</tbody></table></div>
    ${pages > 1 ? `<div class="pager">
      ${page > 1 ? `<a class="btn" href="${link(kind, sort, page - 1)}">← 이전</a>` : ''}
      <span class="muted num">${page} / ${pages}</span>
      ${page < pages ? `<a class="btn" href="${link(kind, sort, page + 1)}">다음 →</a>` : ''}
    </div>` : ''}
  </div>`;
  return {
    html,
    title: `${RANK_KINDS[kind].label} 순위`,
    mount: () => $$('[data-href]').forEach((b) => (b.onclick = () => navigate(b.dataset.href))),
  };
}

/* ---------------------------------------------------------------- 페이지: 접속자 */

const WEEK = ['월', '화', '수', '목', '금', '토', '일'];

/* 요일(월=0)×시각(한국 시간) 평균 접속자. collect.py 의 online_stats() */
function heatmap(heat) {
  const avg = heat?.avg;
  const vals = (avg || []).flat().filter((v) => v != null);
  if (!vals.length) return '<div class="empty">아직 시간대별 기록이 부족합니다.</div>';
  const max = Math.max(1, ...vals);
  const kst = new Date(Date.now() + 9 * 3600e3); // UTC 값으로 읽으면 한국 시간
  const nowW = (kst.getUTCDay() + 6) % 7, nowH = kst.getUTCHours();
  let cells = '<div></div>' + Array.from({ length: 24 }, (_, h) => `<div class="hm-h">${h % 3 ? '' : h}</div>`).join('');
  const slots = [];
  avg.forEach((row, w) => {
    cells += `<div class="hm-d">${WEEK[w]}</div>`;
    row.forEach((v, h) => {
      if (v != null) slots.push([v, w, h]);
      const a = v == null ? 0 : 0.07 + 0.93 * (v / max);
      cells += `<div class="hm-c${v == null ? ' na' : ''}${w === nowW && h === nowH ? ' now' : ''}" style="--a:${a.toFixed(3)}" title="${WEEK[w]}요일 ${h}시 · ${v == null ? '기록 없음' : `평균 ${int(v)}명`}"></div>`;
    });
  });
  slots.sort((a, b) => b[0] - a[0]);
  const fmtSlot = ([v, w, h]) => `${WEEK[w]} ${h}시 <b class="num">${int(v)}</b>명`;
  return `<div class="heatmap" role="img" aria-label="요일·시간대별 평균 접속자">${cells}</div>
    <div class="hm-legend"><span>가장 붐빔: ${slots.slice(0, 3).map(fmtSlot).join(', ')}</span><span>${slots.length < 168 ? '기록된 시간 중 ' : ''}가장 한산: ${fmtSlot(slots[slots.length - 1])}</span>
    <span class="hm-scale"><i style="--a:.07"></i>적음<i style="--a:.5"></i><i style="--a:1"></i>많음</span><span class="muted">테두리는 지금${slots.length < 168 ? ' · 점선 칸은 수집하는 PC 가 꺼져 있던 시간' : ''}</span></div>`;
}

async function pageOnline() {
  const d = await api('online');
  const peaks = [d.peak24h && `24시간 최고 <b>${int(d.peak24h[1])}</b>명`, d.peak7d && `7일 최고 <b>${int(d.peak7d[1])}</b>명`].filter(Boolean);
  const html = `
  <section class="hero"><h1>현재 접속자 <span class="grad">${int(d.total)}</span>명</h1>
    <p>${ago(d.fetchedAt)} 기준 · 서버 목록은 최대 ${intervalMin()}분 늦을 수 있습니다.${peaks.length ? ' · ' + peaks.join(' · ') : ''}</p></section>
  <div class="split">
    <section class="card">
      <div class="card-head"><h2 class="card-title">플레이어</h2><input class="filter" id="online-filter" placeholder="이름, 마을, 국가로 거르기" aria-label="접속자 거르기"></div>
      ${d.players.length ? `<div class="chips">${d.players
        .map((p) => `<a class="chip" data-name="${esc([p.name, p.town, p.nation].join(' ').toLowerCase())}" href="#/resident/${enc(p.name)}" title="${esc([p.town, p.nation].filter(Boolean).join(' · ') || '무소속')}">${head(p.name, 18)}${esc(p.name)}${p.town ? `<span class="num">${esc(p.town)}</span>` : ''}</a>`)
        .join('')}</div>` : '<div class="empty">지금 접속한 플레이어가 없습니다.</div>'}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">국가별 접속</h2></div>
      ${rankRows(d.byNation.slice(0, 25), ([n]) => `<span class="rank-name">${n ? ln(n) : '<span class="muted">무소속</span>'}</span>`, ([, c]) => `${c}명`)}
    </section>
  </div>
  ${d.heat ? `<section class="card" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">시간대별 평균 접속자</h2>
      <div class="card-sub">최근 4주 · 한국 시간${d.heat.since ? ` · ${shortDate(d.heat.since)}부터 기록` : ''} · 색이 진할수록 접속자가 많습니다</div></div></div>
    ${heatmap(d.heat)}
  </section>` : ''}`;
  return { html, title: '접속자', mount: () => wireFilter('#online-filter', '.chip[data-name]') };
}

/* ---------------------------------------------------------------- 페이지: 활동 기록 */

const ACTIVITY_FILTERS = {
  all: ['전체', ''],
  town: ['마을 가입/탈퇴', 'town_join,town_leave,town_move'],
  nation: ['국가 가입/탈퇴', 'nation_join,nation_leave,nation_move'],
  rank: ['랭크', 'town_rank,nation_rank'],
  title: ['칭호', 'title'],
  new: ['신규 주민', 'resident_new'],
  gov: ['마을·국가 변화', 'town_new,town_gone,town_mayor,town_nation,nation_new,nation_gone,nation_leader'],
  rename: ['이름 변경', 'resident_rename,town_rename,nation_rename'],
  diplo: ['외교', 'nation_ally,nation_unally,nation_enemy,nation_unenemy'],
};

async function pageActivity() {
  const p = currentRoute().query;
  const f = ACTIVITY_FILTERS[p.get('f')] ? p.get('f') : 'all';
  let name = (p.get('q') || '').trim();
  const types = ACTIVITY_FILTERS[f][1];
  const q = (offset) => `events?limit=50&offset=${offset}${types ? `&types=${types}` : ''}${name ? `&q=${enc(name)}` : ''}`;
  const href = (k) => {
    const sp = new URLSearchParams();
    if (k !== 'all') sp.set('f', k);
    if (name) sp.set('q', name);
    return `#/activity${sp.toString() ? '?' + sp : ''}`;
  };
  let d = await api(q(0));
  let offset = 0, lastKey = null;

  function body() {
    const { html: rows, key } = eventRowsByDay(d.events);
    offset = d.events.length;
    lastKey = key;
    const count = name || types ? `<div class="sub-note act-count">최근 ${int(d.all)}건 중 <b>${int(d.total)}</b>건${name ? ` · ‘${esc(name)}’` : ''}</div>` : '';
    const list = d.events.length
      ? `<div class="ev-list">${rows}</div>`
      : eventList([], name ? `‘${esc(name)}’ 이(가) 나오는 활동이 최근 기록에 없습니다.<br><span class="muted">주민·마을·국가 페이지에는 더 오래된 기록도 있습니다.</span>` : undefined);
    return `${count}${list}${d.events.length < d.total ? '<div class="pager"><button class="btn" id="act-more">더 보기</button></div>' : ''}`;
  }

  const html = `
  <section class="hero"><h1>활동 기록</h1><p>${intervalMin()}분마다 수집할 때 직전 상태와 비교해 생긴 변화입니다.</p></section>
  <div class="card" style="margin-top:22px">
    <div class="card-head">
      <div class="tabs">${Object.entries(ACTIVITY_FILTERS).map(([k, [label]]) => `<a href="${href(k)}" data-f="${k}" class="${k === f ? 'on' : ''}">${label}</a>`).join('')}</div>
      <input class="filter act-q" id="act-q" type="search" value="${esc(name)}" placeholder="이름으로 찾기 (주민·마을·국가)" aria-label="이름으로 찾기" autocomplete="off" spellcheck="false">
    </div>
    <div id="act-body">${body()}</div>
  </div>`;

  return {
    html,
    title: '활동 기록',
    mount: () => {
      const bodyEl = $('#act-body'), input = $('#act-q');
      const wireMore = () => {
        const more = $('#act-more');
        if (!more) return;
        more.onclick = async () => {
          more.disabled = true;
          const n = await api(q(offset)).catch(() => ({ events: [], total: 0 }));
          const { html: rows, key } = eventRowsByDay(n.events, lastKey);
          lastKey = key;
          offset += n.events.length;
          $('.ev-list', bodyEl)?.insertAdjacentHTML('beforeend', rows);
          if (!n.events.length || offset >= n.total) more.parentElement.remove();
          else more.disabled = false;
        };
      };
      wireMore();
      let timer, seq = 0;
      input.oninput = () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          name = input.value.trim();
          // 주소만 바꾼다(hashchange 가 나지 않아 페이지를 다시 그리지 않음). 새로고침·공유하면 같은 검색이 열린다.
          history.replaceState(null, '', href(f));
          $$('.tabs a[data-f]').forEach((a) => (a.href = href(a.dataset.f)));
          const my = ++seq;
          const nd = await api(q(0)).catch(() => null);
          if (!nd || my !== seq) return;
          d = nd;
          bodyEl.innerHTML = body();
          wireMore();
        }, 220);
      };
    },
  };
}

/* ---------------------------------------------------------------- 페이지: 마을 */

async function pageTown(name) {
  const d = await api('town?name=' + enc(name));
  const t = d.town, row = d.row;
  const richest = d.members[0];
  const board = realBoard(t.townBoard);
  const evs = d.events;
  const membership = evs.filter((e) => ['town_join', 'town_leave', 'town_move'].includes(e.type));
  const isJoin = (e) => e.type === 'town_join' || (e.type === 'town_move' && e.to === t.name);
  const isLeave = (e) => e.type === 'town_leave' || (e.type === 'town_move' && e.from === t.name);

  const memberRows = membership.map((e) => {
    const join = isJoin(e);
    const note = e.type === 'town_move' ? (join ? `이전 마을: ${lt(e.from)}` : `옮긴 마을: ${lt(e.to)}`) : '';
    return `<div class="ev"><div class="ev-sub">${head(e.r, 22)}${lr(e.r)}</div>
      <span class="tag ${join ? 'tag-green' : 'tag-red'}">${join ? '가입' : '탈퇴'}</span>
      <div class="ev-detail">${note}</div><time title="${esc(fullDate(e.t))}">${ago(e.t)}</time></div>`;
  });

  const html = `
  <nav class="crumbs"><a href="#/">대시보드</a>›${t.nation ? `<a href="#/nation/${enc(t.nation)}">${esc(t.nation)}</a>›` : ''}<b>${esc(t.name)}</b></nav>

  <section class="card">
    <div class="profile">
      ${letterAvatar(t.name, 'town')}
      <div class="profile-main">
        <div class="profile-title">
          <h1>${esc(t.name)}</h1>
          <div class="badges">
            <span class="tag tag-green">시장: ${esc(t.mayor || '-')}</span>
            ${t.nation ? `<span class="tag tag-blue">소속 국가: ${esc(t.nation)}</span>` : '<span class="tag tag-gray">무소속</span>'}
            ${t.founder ? `<span class="tag tag-purple">설립자: ${esc(t.founder)}</span>` : ''}
          </div>
        </div>
        <div class="facts">
          ${fact('시장', lr(t.mayor))}
          ${fact('소속 국가', ln(t.nation))}
          ${fact('총 주민 수', `${int(t.memberCount)}명`)}
          ${fact('접속 중', `${int(row.online)}명`)}
          ${fact('마을 금고', `<span class="num">${gold(t.balance)}</span>`)}
          ${fact('클레임 영토', `<span class="num">${int(t.claimSize)}</span> 청크`)}
          ${fact('설립일', esc(fullDate(t.registered)))}
        </div>
      </div>
    </div>
  </section>

  ${board ? `<section class="card" style="margin-top:16px"><h2 class="card-title" style="margin-bottom:12px">마을 공지사항</h2><div class="board">${mc(board)}</div></section>` : ''}

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><h2 class="card-title">경제 및 영토 현황</h2><span class="pill">금고 순위 ${d.balanceRank ? `#${d.balanceRank}` : '-'} / ${d.totalTowns}</span></div>
      <div class="grid g2">
        ${box('마을 금고 잔고', gold(t.balance))}
        ${box('마을 + 주민 총 자산', gold(d.assets), 'green')}
      </div>
      <div class="box" style="margin-top:14px;display:flex;justify-content:space-between;align-items:center;gap:12px">
        <div><div class="box-k">마을 최고 부자 주민</div><div style="margin-top:6px;display:flex;gap:8px;align-items:center">${richest ? `${head(richest.name, 22)}${lr(richest.name)}` : '-'}</div></div>
        <div style="text-align:right"><div class="box-k">보유 잔고</div><div class="box-v">${richest ? gold(richest.balance) : '-'}</div></div>
      </div>
      <div style="margin-top:10px">
        ${kv('주민 보유 합계', `<span class="num">${gold(d.memberCash)}</span>`)}
        ${kv('클레임 영토 크기', `${int(t.claimSize)} 청크`)}
        ${kv('마을 설립자', lr(t.founder))}
        ${kv('국가 가입일', t.nation && t.joinedNationAt ? esc(fullDate(t.joinedNationAt)) : '-')}
        ${kv('스폰 좌표', `<span class="mono" title="${esc(t.spawn || '')}">${parseSpawn(t.spawn)}</span>`)}
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2 class="card-title">보안 및 소속 주민</h2><span class="pill">총 ${int(d.members.length)}명</span></div>
      <div class="grid g2">
        <div class="box"><div class="box-k">트러스트 주민 <span class="tag tag-blue" style="float:right">${d.trusted.length}명</span></div>
          <div class="name-list">${d.trusted.length ? d.trusted.map(lr).join(', ') : '<span class="muted">등록된 트러스트 없음</span>'}</div></div>
        <div class="box"><div class="box-k">아웃로 (무법자) <span class="tag tag-red" style="float:right">${d.outlaws.length}명</span></div>
          <div class="name-list">${d.outlaws.length ? d.outlaws.map(lr).join(', ') : '<span class="muted">등록된 아웃로 없음</span>'}</div></div>
      </div>
      <div class="card-head" style="margin:16px 0 10px"><div class="card-sub">소속 주민 목록 · 잔고 순</div><input class="filter" id="member-filter" placeholder="주민 거르기" aria-label="주민 거르기"></div>
      <div class="chips chips-scroll">${d.members
        .map((r) => `<a class="chip" data-name="${esc(r.name.toLowerCase())}" href="#/resident/${enc(r.name)}" title="${esc([r.townRanks, r.online ? '접속 중' : '마지막 접속 ' + ago(r.lastOnline)].filter(Boolean).join(' · '))}">${r.online ? dot(true) : ''}${head(r.name, 18)}${esc(r.name)}<span class="num">${short(r.balance)}</span></a>`)
        .join('')}</div>
    </section>
  </div>

  ${trendCard('town', d.trend)}

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><div><h2 class="card-title">주간 인구 흐름</h2><div class="card-sub">최근 7일간 추이</div></div>
        <div class="flow-legend"><span><i style="background:var(--green)"></i>가입</span><span><i style="background:var(--red)"></i>탈퇴</span></div></div>
      ${flowChart(evs, isJoin, isLeave)}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">주민 가입 및 탈퇴 이력</h2><span class="pill">최근 ${membership.length}건</span></div>
      ${memberRows.length ? `<div class="ev-list chips-scroll">${memberRows.join('')}</div>` : eventList([], '기록된 가입·탈퇴 이력이 없습니다')}
    </section>
  </div>

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><h2 class="card-title">시장 변경 이력</h2><span class="pill">${evs.filter((e) => e.type === 'town_mayor').length}건</span></div>
      ${eventList(evs.filter((e) => e.type === 'town_mayor'), '기록된 시장 변경 이력이 없습니다')}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">소속 국가 이동 이력</h2><span class="pill">${evs.filter((e) => e.type === 'town_nation').length}건</span></div>
      ${eventList(evs.filter((e) => e.type === 'town_nation'), '기록된 소속 국가 이동 이력이 없습니다')}
    </section>
  </div>`;
  return {
    html,
    title: t.name,
    mount: () => { wireFilter('#member-filter', '.chip[data-name]'); mountTrend('town', d.trend); },
  };
}

/* ---------------------------------------------------------------- 페이지: 국가 */

async function pageNation(name) {
  const d = await api('nation?name=' + enc(name));
  const n = d.nation, row = d.row;
  const board = realBoard(n.nationBoard);
  const evs = d.events;
  const isJoin = (e) => e.type === 'nation_join' || (e.type === 'nation_move' && e.to === n.name) || (e.type === 'town_nation' && e.to === n.name);
  const isLeave = (e) => e.type === 'nation_leave' || (e.type === 'nation_move' && e.from === n.name) || (e.type === 'town_nation' && e.from === n.name);

  const townRows = d.towns.map((t, i) => `<tr><td class="num muted">${i + 1}</td>
    <td>${lt(t.name)}${t.name === n.capital ? ' <span class="tag tag-yellow">수도</span>' : ''}</td><td>${lr(t.mayor)}</td>
    <td class="r num">${int(t.members)}</td><td class="r num">${int(t.claims)}</td><td class="r num">${gold(t.balance)}</td></tr>`);

  const html = `
  <nav class="crumbs"><a href="#/">대시보드</a>›<b>${esc(n.name)}</b></nav>

  <section class="card">
    <div class="profile">
      ${letterAvatar(n.name, 'nation')}
      <div class="profile-main">
        <div class="profile-title">
          <h1>${esc(n.name)}</h1>
          <div class="badges">
            <span class="tag tag-green">지도자: ${esc(n.leader || '-')}</span>
            <span class="tag tag-yellow">수도: ${esc(n.capital || '-')}</span>
          </div>
        </div>
        <div class="facts">
          ${fact('지도자', lr(n.leader))}
          ${fact('수도', lt(n.capital))}
          ${fact('마을 수', `${int(row.towns)}개`)}
          ${fact('주민 수', `${int(n.memberCount)}명`)}
          ${fact('접속 중', `${int(d.onlineMembers.length)}명`)}
          ${fact('총 클레임', `<span class="num">${int(row.claims)}</span> 청크`)}
          ${fact('설립일', esc(fullDate(n.registered)))}
        </div>
      </div>
    </div>
  </section>

  ${board ? `<section class="card" style="margin-top:16px"><h2 class="card-title" style="margin-bottom:12px">국가 공지사항</h2><div class="board">${mc(board)}</div></section>` : ''}

  <div class="grid g4" style="margin-top:16px">
    ${stat('🏦', '국고', short(n.balance), gold(n.balance), `국고 순위 #${d.balanceRank || '-'} / ${d.totalNations}`)}
    ${stat('💎', '국가 총 자산', short(row.assets), gold(row.assets), '국고 + 마을 금고 + 주민 잔고')}
    ${stat('👥', '주민 보유 합계', short(d.residentCash), gold(d.residentCash), `1인 평균 ${short(n.memberCount ? d.residentCash / n.memberCount : 0)}`)}
    ${stat('🗺️', '총 클레임', int(row.claims), int(row.claims) + ' 청크', `마을 평균 ${int(row.towns ? row.claims / row.towns : 0)} 청크`)}
  </div>

  <div class="split">
    <div class="stack">
      <section class="card">
        <div class="card-head"><h2 class="card-title">소속 마을</h2><span class="pill">${d.towns.length}개</span></div>
        <div class="table-wrap"><table class="tbl"><thead><tr><th>#</th><th>마을</th><th>시장</th><th class="r">주민</th><th class="r">클레임</th><th class="r">금고</th></tr></thead>
        <tbody>${townRows.join('')}</tbody></table></div>
      </section>
      ${trendCard('nation', d.trend)}
    </div>
    <div class="stack">
      <section class="card">
        <div class="card-head"><h2 class="card-title">외교</h2><a class="pill" href="#/diplomacy">관계도 →</a></div>
        <div class="box-k" style="margin-bottom:8px">동맹 <span class="tag tag-green">${d.allies.length}</span></div>
        <div class="chips">${d.allies.length ? d.allies.map((a) => `<span class="chip">${ln(a)}</span>`).join('') : '<span class="muted">없음</span>'}</div>
        <div class="box-k" style="margin:16px 0 8px">적대 <span class="tag tag-red">${d.enemies.length}</span></div>
        <div class="chips">${d.enemies.length ? d.enemies.map((a) => `<span class="chip">${ln(a)}</span>`).join('') : '<span class="muted">없음</span>'}</div>
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">국가 부자 순위</h2></div>
        ${rankRows(d.topResidents.slice(0, 10), (r) => `${head(r.name, 22)}<span class="rank-name">${lr(r.name)}</span>`, (r) => gold(r.balance))}
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">접속 중인 국민</h2><span class="pill">${d.onlineMembers.length}명</span></div>
        ${d.onlineMembers.length ? `<div class="chips">${d.onlineMembers.map((r) => `<a class="chip" href="#/resident/${enc(r.name)}">${head(r.name, 18)}${esc(r.name)}</a>`).join('')}</div>` : '<div class="empty">지금 접속한 국민이 없습니다.</div>'}
      </section>
    </div>
  </div>

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><div><h2 class="card-title">주간 인구 흐름</h2><div class="card-sub">최근 7일 · 주민 가입/탈퇴 + 마을 편입/이탈</div></div>
        <div class="flow-legend"><span><i style="background:var(--green)"></i>가입</span><span><i style="background:var(--red)"></i>탈퇴</span></div></div>
      ${flowChart(evs, isJoin, isLeave)}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">국가 활동 기록</h2><span class="pill">최근 ${evs.length}건</span></div>
      <div class="chips-scroll">${eventList(evs, '기록된 활동이 없습니다')}</div>
    </section>
  </div>`;
  return { html, title: n.name, mount: () => mountTrend('nation', d.trend) };
}

/* ---------------------------------------------------------------- 페이지: 외교 관계도 */

const BLOC_COLORS = ['#8b7bff', '#4fd1ff', '#34d399', '#fbbf24', '#f472b6', '#fb923c', '#a3e635', '#c4a1ff', '#60a5fa', '#2dd4bf'];
const NO_BLOC = '#7c84b8';
const DIPLO_TYPES = 'nation_ally,nation_unally,nation_enemy,nation_unenemy';
const pairKey = (a, b) => (a < b ? `${a}\n${b}` : `${b}\n${a}`);

/* nations.json 의 allies/enemies 로 동맹·적대 관계와 동맹 블록(동맹으로 이어진 국가 묶음)을 만든다. */
function diplomacy(rows) {
  const byName = new Map(rows.map((r) => [r.name, r]));
  const allyMap = new Map(), enemies = [];
  for (const r of rows) {
    for (const x of r.allies || []) {
      if (x === r.name || !byName.has(x)) continue;
      const k = pairKey(r.name, x);
      if (allyMap.has(k)) allyMap.get(k).mutual = true;
      else allyMap.set(k, { a: r.name, b: x, mutual: false });
    }
    for (const x of r.enemies || []) {
      if (x === r.name || !byName.has(x)) continue;
      enemies.push({ a: r.name, b: x, mutual: (byName.get(x).enemies || []).includes(r.name) });
    }
  }
  const allies = [...allyMap.values()];
  const parent = new Map(rows.map((r) => [r.name, r.name]));
  const find = (x) => {
    while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); }
    return x;
  };
  for (const { a, b } of allies) parent.set(find(a), find(b));
  const groups = new Map();
  for (const r of rows) {
    const g = find(r.name);
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(r);
  }
  const sum = (ns, k) => ns.reduce((n, r) => n + (r[k] || 0), 0);
  const blocs = [...groups.values()].filter((g) => g.length > 1).map((ns) => {
    ns.sort((x, y) => y.members - x.members || x.name.localeCompare(y.name));
    return { lead: ns[0].name, nations: ns, members: sum(ns, 'members'), towns: sum(ns, 'towns'), claims: sum(ns, 'claims'), assets: sum(ns, 'assets') };
  }).sort((x, y) => y.members - x.members);
  const blocOf = new Map();
  blocs.forEach((b, i) => {
    b.color = BLOC_COLORS[i % BLOC_COLORS.length];
    b.nations.forEach((r) => blocOf.set(r.name, i));
  });
  const related = new Set();
  for (const e of [...allies, ...enemies]) { related.add(e.a); related.add(e.b); }
  return { byName, allies, enemies, blocs, blocOf, related };
}

/* 한 블록과 적대하는(어느 쪽이 선언했든) 바깥 국가를 블록 단위로 묶은 칩 */
function blocFoes(dip, i) {
  const mine = new Set(dip.blocs[i].nations.map((r) => r.name));
  const foes = new Set();
  for (const e of dip.enemies) {
    if (mine.has(e.a) && !mine.has(e.b)) foes.add(e.b);
    else if (mine.has(e.b) && !mine.has(e.a)) foes.add(e.a);
  }
  const byBloc = new Map(), lone = [];
  for (const f of foes) {
    const j = dip.blocOf.get(f);
    if (j == null) lone.push(f);
    else byBloc.set(j, (byBloc.get(j) || 0) + 1);
  }
  const dotc = (c) => `<i class="bloc-dot" style="--bc:${c}"></i>`;
  return [
    ...[...byBloc.entries()].sort((a, b) => a[0] - b[0])
      .map(([j, c]) => `<span class="chip">${dotc(dip.blocs[j].color)}${esc(dip.blocs[j].lead)} 블록${c > 1 ? `<span class="num">${c}개국</span>` : ''}</span>`),
    ...lone.sort().map((f) => `<span class="chip">${ln(f)}</span>`),
  ];
}

function blocCard(dip, i) {
  const b = dip.blocs[i];
  const foes = blocFoes(dip, i);
  return `<section class="card bloc-card" style="--bc:${b.color}">
    <div class="card-head"><h3 class="card-title"><i class="bloc-dot" style="--bc:${b.color}"></i>${esc(b.lead)} 블록</h3><span class="pill">${b.nations.length}개국</span></div>
    <div class="bloc-stats"><span>주민 <b>${int(b.members)}</b>명</span><span>마을 <b>${int(b.towns)}</b></span><span>클레임 <b>${int(b.claims)}</b></span><span>총 자산 <b>${short(b.assets)}</b></span></div>
    <div class="chips">${b.nations.map((r) => `<a class="chip" href="#/nation/${enc(r.name)}">${esc(r.name)}<span class="num">${int(r.members)}명</span></a>`).join('')}</div>
    ${foes.length ? `<div class="bloc-foes"><span class="muted">적대</span>${foes.join('')}</div>` : ''}
  </section>`;
}

/* 힘 기반 배치(Fruchterman-Reingold). 동맹은 끌어당기고 적대는 조금 더 밀어낸다. 난수를 쓰지 않아
   같은 데이터면 같은 그림이 나온다. nodes: {id, r, hw: 이름표까지 포함한 반너비, bloc} 에 x, y 를 채운다. */
function layoutDiplo(nodes, ally, foe, W, H) {
  const n = nodes.length;
  const k = Math.sqrt((W * H) / Math.max(1, n)) * 0.6;
  // 가운데로 끄는 힘: 화면 40% 지점에서 나머지 국가들이 미는 힘과 비슷해지도록 잡는다.
  const gx = (n * k * k) / (0.4 * W) ** 2, gy = (n * k * k) / (0.4 * H) ** 2;
  const nb = Math.max(1, ...nodes.map((d) => d.bloc + 1));
  nodes.forEach((d) => {
    const h = hue(d.id);
    const ang = d.bloc >= 0 ? ((d.bloc + 0.5) / nb) * 2 * Math.PI + ((h % 41) - 20) / 60 : (h / 360) * 2 * Math.PI;
    const rad = d.bloc >= 0 ? 0.24 : 0.38;
    d.x = W / 2 + Math.cos(ang) * rad * W;
    d.y = H / 2 + Math.sin(ang) * rad * H;
  });
  const pull = (a, b, f) => { // f > 0 이면 서로 끌고, f < 0 이면 민다
    const dx = a.x - b.x, dy = a.y - b.y, dist = Math.hypot(dx, dy) || 0.01;
    const q = f(dist) / dist;
    a.dx -= dx * q; a.dy -= dy * q; b.dx += dx * q; b.dy += dy * q;
  };
  let temp = Math.min(W, H) / 5;
  for (let it = 0; it < 420; it++) {
    for (const d of nodes) { d.dx = -(d.x - W / 2) * gx; d.dy = -(d.y - H / 2) * gy; }
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) pull(nodes[i], nodes[j], (dist) => -(k * k) / dist);
    for (const [a, b] of ally) pull(a, b, (dist) => (dist * dist) / k);
    for (const [a, b] of foe) pull(a, b, (dist) => -(k * k * 0.35) / dist);
    for (const d of nodes) {
      const len = Math.hypot(d.dx, d.dy) || 1, step = Math.min(len, temp);
      d.x += (d.dx / len) * step;
      d.y += (d.dy / len) * step;
    }
    temp = Math.max(0.3, temp * 0.985);
  }
  const clamp = () => nodes.forEach((d) => {
    d.x = Math.max(d.hw + 4, Math.min(W - d.hw - 4, d.x));
    d.y = Math.max(d.r + 6, Math.min(H - d.r - 20, d.y));
  });
  // 그림이 화면을 채우도록 늘리거나 줄인다.
  const x0 = Math.min(...nodes.map((d) => d.x - d.hw)), x1 = Math.max(...nodes.map((d) => d.x + d.hw));
  const y0 = Math.min(...nodes.map((d) => d.y - d.r)), y1 = Math.max(...nodes.map((d) => d.y + d.r + 16));
  const sx = Math.min(2.2, (W - 12) / Math.max(1, x1 - x0)), sy = Math.min(2.2, (H - 12) / Math.max(1, y1 - y0));
  nodes.forEach((d) => { d.x = W / 2 + (d.x - (x0 + x1) / 2) * sx; d.y = H / 2 + (d.y - (y0 + y1) / 2) * sy; });
  clamp();
  // 원과 아래 이름표를 상자로 보고 겹친 상자를 서로 민다.
  for (let it = 0; it < 240; it++) {
    let moved = false;
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const a = nodes[i], b = nodes[j];
        const ox = a.hw + b.hw + 6 - Math.abs(a.x - b.x);
        const oy = a.r + b.r + 20 - Math.abs(a.y - b.y);
        if (ox <= 0 || oy <= 0) continue;
        moved = true;
        if (ox < oy) { const s = a.x < b.x ? -1 : 1; a.x += (s * ox) / 2; b.x -= (s * ox) / 2; }
        else { const s = a.y < b.y ? -1 : 1; a.y += (s * oy) / 2; b.y -= (s * oy) / 2; }
      }
    }
    clamp();
    if (!moved) break;
  }
}

let measureCtx;
function textWidth(text, font) {
  measureCtx = measureCtx || document.createElement('canvas').getContext('2d');
  measureCtx.font = font;
  return measureCtx.measureText(text).width;
}

function drawDiplo(box, dip) {
  const W = Math.max(300, Math.round(box.clientWidth));
  const narrow = W < 620;
  const H = narrow ? Math.round(Math.min(680, W * 1.55)) : Math.round(Math.max(440, Math.min(680, W * 0.6)));
  const sc = Math.max(0.62, Math.min(1, W / 1000));
  const font = `600 ${narrow ? 10 : 11.5}px ${getComputedStyle(document.body).fontFamily}`;
  const nodes = [...dip.related].map((name) => {
    const r = dip.byName.get(name);
    return { id: name, members: r.members, bloc: dip.blocOf.get(name) ?? -1, r: (5 + Math.sqrt(r.members) * 0.9) * sc };
  }).sort((a, b) => b.members - a.members || a.id.localeCompare(b.id));
  if (!nodes.length) { box.innerHTML = '<div class="empty">동맹·적대 관계가 없습니다.</div>'; return; }
  // 좁은 화면에서는 큰 국가만 이름을 적고 나머지는 가리키거나 눌렀을 때 보인다.
  nodes.forEach((d, i) => {
    d.label = !narrow || i < 14;
    d.hw = Math.max(d.r, d.label ? textWidth(d.id, font) / 2 + 2 : 0);
  });
  const at = new Map(nodes.map((d) => [d.id, d]));
  const ally = dip.allies.map((e) => [at.get(e.a), at.get(e.b)]);
  const foePairs = new Map();
  for (const e of dip.enemies) foePairs.set(pairKey(e.a, e.b), [at.get(e.a), at.get(e.b)]);
  layoutDiplo(nodes, ally, [...foePairs.values()], W, H);

  const line = (cls, a, b, extra = '', pad = 0) => {
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
    const x1 = a.x + (dx / d) * a.r, y1 = a.y + (dy / d) * a.r;
    const x2 = b.x - (dx / d) * (b.r + pad), y2 = b.y - (dy / d) * (b.r + pad);
    return `<line class="${cls}" data-a="${esc(a.id)}" data-b="${esc(b.id)}" x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}"${extra}/>`;
  };
  let edges = '';
  const seen = new Set();
  for (const e of dip.enemies) {
    const a = at.get(e.a), b = at.get(e.b);
    if (!e.mutual) { edges += line('dg-foe one', a, b, ' marker-end="url(#dg-arrow)"', 2); continue; }
    const k = pairKey(e.a, e.b);
    if (!seen.has(k)) { seen.add(k); edges += line('dg-foe', a, b); }
  }
  for (const [a, b] of ally) edges += line('dg-ally', a, b);
  const color = (d) => (d.bloc >= 0 ? dip.blocs[d.bloc].color : NO_BLOC);
  const nodeSvg = nodes.map((d) => `<a class="dg-node" href="#/nation/${enc(d.id)}" data-id="${esc(d.id)}" transform="translate(${d.x.toFixed(1)},${d.y.toFixed(1)})">
      <circle r="${d.r.toFixed(1)}" fill="${color(d)}" stroke="${color(d)}"/>
      <text${d.label ? '' : ' class="mini"'} y="${(d.r + 13).toFixed(1)}" text-anchor="middle">${esc(d.id)}</text>
      <title>${esc(d.id)} · 주민 ${int(d.members)}명${d.bloc >= 0 ? ` · ${esc(dip.blocs[d.bloc].lead)} 블록` : ''}</title></a>`).join('');
  box.innerHTML = `<svg class="dg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="국가 동맹·적대 관계도">
    <defs><marker id="dg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#f87171"/></marker></defs>
    <g>${edges}</g><g>${nodeSvg}</g></svg>`;

  // 가리킨 국가와 이어진 국가·관계만 또렷하게
  const svg = $('svg', box);
  const near = new Map(nodes.map((d) => [d.id, new Set([d.id])]));
  for (const e of [...dip.allies, ...dip.enemies]) { near.get(e.a).add(e.b); near.get(e.b).add(e.a); }
  const focus = (id) => {
    const set = near.get(id);
    svg.classList.toggle('focus', !!set);
    if (!set) return;
    $$('.dg-node', svg).forEach((x) => x.classList.toggle('hl', set.has(x.dataset.id)));
    $$('line', svg).forEach((l) => l.classList.toggle('hl', l.dataset.a === id || l.dataset.b === id));
  };
  const nodeId = (t) => t?.closest?.('.dg-node')?.dataset.id;
  let touch = false, picked = null;
  svg.addEventListener('pointerdown', (ev) => { touch = ev.pointerType === 'touch'; });
  svg.addEventListener('pointerover', (ev) => { if (ev.pointerType !== 'touch' && nodeId(ev.target)) focus(nodeId(ev.target)); });
  svg.addEventListener('pointerout', (ev) => { if (ev.pointerType !== 'touch' && !nodeId(ev.relatedTarget)) focus(null); });
  svg.addEventListener('focusin', (ev) => { if (ev.target.matches(':focus-visible')) focus(nodeId(ev.target)); });
  svg.addEventListener('focusout', () => { if (!touch) focus(null); });
  // 터치 화면에서는 가리킬 수 없으니 첫 번째 누르기로 강조하고, 같은 국가를 한 번 더 누르면 이동한다
  svg.addEventListener('click', (ev) => {
    if (!touch) return;
    touch = false;
    const id = nodeId(ev.target) || null;
    if (id && id === picked) return;
    ev.preventDefault();
    picked = id;
    focus(id);
  });
}

function mountDiplo(root, dip) {
  if (!root) return;
  const box = $('.dg-box', root);
  $$('[data-mode]', root).forEach((b) => (b.onclick = () => {
    $$('[data-mode]', root).forEach((x) => x.classList.toggle('on', x === b));
    box.classList.remove('only-ally', 'only-foe');
    if (b.dataset.mode) box.classList.add(b.dataset.mode);
  }));
  let lastW = 0, raf = 0;
  const draw = () => {
    const w = box.clientWidth;
    if (w && Math.abs(w - lastW) > 40) { lastW = w; drawDiplo(box, dip); }
  };
  const ro = new ResizeObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); });
  ro.observe(box);
  onCleanup(() => ro.disconnect());
  draw();
}

async function pageDiplomacy() {
  const [nj, evd] = await Promise.all([getJSON('nations.json'), api(`events?limit=20&types=${DIPLO_TYPES}`)]);
  const rows = nj.rows;
  if (!rows.some((r) => Array.isArray(r.allies))) {
    return { html: stateHTML('외교 정보를 준비하는 중입니다', `다음 수집(최대 ${intervalMin()}분) 뒤에 표시됩니다.`), title: '외교 관계도' };
  }
  const dip = diplomacy(rows);
  const mutualFoes = dip.enemies.filter((e) => e.mutual).length / 2;
  const neutral = rows.filter((r) => !dip.related.has(r.name)).sort((a, b) => b.members - a.members);
  const hated = new Map();
  for (const e of dip.enemies) hated.set(e.b, (hated.get(e.b) || 0) + 1);
  const hatedTop = [...hated.entries()].sort((a, b) => b[1] - a[1] || dip.byName.get(b[0]).members - dip.byName.get(a[0]).members).slice(0, 10);
  const foeRows = [], seen = new Set();
  for (const e of dip.enemies) {
    if (e.mutual) {
      const k = pairKey(e.a, e.b);
      if (seen.has(k)) continue;
      seen.add(k);
    }
    foeRows.push(e);
  }
  const size = (e) => dip.byName.get(e.a).members + dip.byName.get(e.b).members;
  foeRows.sort((x, y) => size(y) - size(x));
  const dotc = (c) => `<i class="bloc-dot" style="--bc:${c}"></i>`;

  const html = `
  <section class="hero"><h1>외교 관계도</h1><p>국가들이 맺은 동맹과 적대 관계입니다. 동맹으로 이어진 국가들을 한 블록으로 묶어 색으로 나눴습니다.</p></section>
  <div class="grid g4" style="margin-top:22px">
    ${stat('🤝', '동맹 블록', int(dip.blocs.length), '', `${int(dip.blocs.reduce((n, b) => n + b.nations.length, 0))}개국이 속함`)}
    ${stat('🔗', '동맹 관계', int(dip.allies.length), '', '서로 맺은 동맹')}
    ${stat('⚔️', '적대 선언', int(dip.enemies.length), '', `서로 적대 ${int(mutualFoes)}쌍`)}
    ${stat('🕊️', '관계 없는 국가', int(neutral.length), '', `전체 ${int(rows.length)}개국 중`)}
  </div>
  <section class="card" style="margin-top:16px" id="dg">
    <div class="card-head">
      <div><h2 class="card-title">관계도</h2><div class="card-sub">원 크기는 주민 수 · ${matchMedia('(hover: none)').matches ? '국가를 누르면 관계가 강조되고, 한 번 더 누르면' : '국가를 가리키면 관계가 강조되고, 누르면'} 국가 페이지로 갑니다</div></div>
      <div class="seg" role="group" aria-label="보기"><button data-mode="" class="on">동맹 + 적대</button><button data-mode="only-ally">동맹만</button><button data-mode="only-foe">적대만</button></div>
    </div>
    <div class="dg-box"></div>
    <div class="dg-legend">
      <span><i class="lg-line ally"></i>동맹</span><span><i class="lg-line foe"></i>서로 적대</span><span><i class="lg-line foe one"></i>한쪽만 적대 선언(화살표 쪽이 대상)</span>
      ${dip.blocs.map((b) => `<span>${dotc(b.color)}${esc(b.lead)} 블록</span>`).join('')}<span>${dotc(NO_BLOC)}동맹 없음</span>
    </div>
  </section>
  ${dip.blocs.length ? `<div class="section-label">동맹 블록 · 주민 수 순</div><div class="grid g2">${dip.blocs.map((b, i) => blocCard(dip, i)).join('')}</div>` : ''}
  <div class="split">
    <section class="card">
      <div class="card-head"><h2 class="card-title">적대 관계</h2><span class="pill">${int(foeRows.length)}건</span></div>
      ${foeRows.length ? `<div class="chips-scroll foe-list">${foeRows.map((e) => `<div class="foe-row">${ln(e.a)}<span class="arrow">${e.mutual ? '⇄' : '→'}</span>${ln(e.b)}${e.mutual ? '<span class="tag tag-red tag-xs">서로 적대</span>' : ''}</div>`).join('')}</div>` : '<div class="empty">적대 관계가 없습니다.</div>'}
    </section>
    <div class="stack">
      <section class="card">
        <div class="card-head"><h2 class="card-title">적대 선언을 많이 받은 국가</h2></div>
        ${rankRows(hatedTop, ([n]) => `<span class="rank-name">${ln(n)}</span>`, ([, c]) => `${c}개국`)}
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">관계 없는 국가</h2><span class="pill">${neutral.length}개국</span></div>
        ${neutral.length ? `<div class="chips chips-scroll">${neutral.map((r) => `<a class="chip" href="#/nation/${enc(r.name)}">${esc(r.name)}<span class="num">${int(r.members)}명</span></a>`).join('')}</div>` : '<div class="empty">모든 국가가 관계를 맺고 있습니다.</div>'}
      </section>
    </div>
  </div>
  <section class="card" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">최근 외교 변화</h2><div class="card-sub">동맹 체결·해제, 적대 선언·해제</div></div><a class="pill" href="#/activity?f=diplo">전체 보기 →</a></div>
    ${eventList(evd.events, '최근 기록에 외교 변화가 없습니다.')}
  </section>`;
  return { html, title: '외교 관계도', mount: () => mountDiplo($('#dg'), dip) };
}

/* ---------------------------------------------------------------- 페이지: 관리자 · 동맹체 */

const la = (n) => (n ? `<a class="lk lk-nation" href="#/admin/alliance/${enc(n)}">${esc(n)}</a>` : '<span class="muted">없음</span>');
const ALLIANCE_FILE_HELP = '동맹체는 수집하는 PC 의 <span class="mono">alliances.json</span> 에 이름과 국가 목록을 적어 정합니다. 저장하면 다음 수집(최대 10분) 때 반영됩니다.';

/* 로그인되어 있으면 page 를, 아니면 비밀번호 입력 화면을 보여준다. */
async function adminGate(page) {
  try {
    const p = await page();
    const path = currentRoute().path;
    const tab = (href, label, on) => `<a class="admin-tab${on ? ' active' : ''}" href="${href}">${label}</a>`;
    p.html = `<div class="admin-bar"><div class="admin-tabs"><span class="tag tag-purple">🔒 관리자</span>
      ${tab('#/admin', '🤝 동맹체 현황', !path.startsWith('/admin/strategic'))}
      ${tab('#/admin/strategic', '⚔️ 전략 물자', path.startsWith('/admin/strategic'))}</div>
      <button class="btn btn-sm" type="button" id="admin-logout">로그아웃</button></div>` + p.html;
    const mount = p.mount;
    p.mount = () => { $('#admin-logout').onclick = adminLogout; mount?.(); };
    return p;
  } catch (e) {
    if (e.status !== 401) throw e;
    return pageAdminLogin(e.message === '관리자 로그인이 필요합니다.' ? '' : e.message);
  }
}

function pageAdminLogin(msg = '') {
  const html = `
  <section class="card admin-login">
    <div class="admin-lock" aria-hidden="true">🔒</div>
    <h1>관리자</h1>
    <p class="muted">동맹체 현황을 보려면 비밀번호를 입력하세요.</p>
    <form id="admin-form" autocomplete="off">
      <input class="filter" id="admin-pw" type="password" placeholder="비밀번호" aria-label="관리자 비밀번호" autocomplete="current-password" required>
      <button class="btn" type="submit" id="admin-submit">들어가기</button>
    </form>
    <div class="admin-msg" id="admin-msg" role="alert">${esc(msg)}</div>
  </section>`;
  const mount = () => {
    const form = $('#admin-form'), input = $('#admin-pw'), out = $('#admin-msg'), btn = $('#admin-submit');
    input.focus();
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      btn.disabled = true;
      out.textContent = '확인 중…';
      try {
        if (await adminLogin(input.value)) return route({ keepScroll: true });
        out.textContent = '비밀번호가 맞지 않습니다.';
        input.select();
      } catch (e) {
        out.textContent = e.message || '확인하지 못했습니다.';
      } finally {
        btn.disabled = false;
      }
    };
  };
  return { html, title: '관리자', mount };
}

/* 현금 변화: +1.2M (초록) / -340K (빨강). 비교할 기록이 아직 없으면 회색 안내 */
const delta = (v, full = false) => {
  if (v === null || v === undefined) return '<span class="muted delta-na" title="기록이 쌓이면 표시됩니다">기록 중</span>';
  const cls = v > 0 ? 'up' : v < 0 ? 'down' : 'flat';
  const txt = full ? int(Math.abs(v)) + 'G' : short(Math.abs(v));
  return `<span class="delta ${cls}" title="${v > 0 ? '+' : v < 0 ? '-' : ''}${int(Math.abs(v))}G">${v > 0 ? '▲ ' : v < 0 ? '▼ ' : ''}${txt}</span>`;
};
const PERIOD_LABEL = { '1h': '1시간', '24h': '24시간', '7d': '7일', '30d': '30일' };

/* 7일 총 자산 추이(선) + 국고·마을 금고·주민 잔고(얇은 선). series: [[t, 총자산, 국고, 마을금고, 주민잔고], ...] */
function cashChart(series) {
  if (!series || series.length < 2) return '<div class="empty">추이를 그리려면 기록이 더 필요합니다.<br><span class="muted">10분마다 쌓입니다.</span></div>';
  const W = 640, H = 200, P = { l: 56, r: 12, t: 12, b: 24 };
  const t0 = series[0][0], t1 = series[series.length - 1][0];
  const lines = [[1, 'var(--accent-2)', 2.4, '총 자산'], [2, 'var(--yellow)', 1.4, '국고'], [3, 'var(--green)', 1.4, '마을 금고'], [4, 'var(--purple)', 1.4, '주민 잔고']];
  const vals = series.flatMap((p) => lines.map(([i]) => p[i]));
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi === lo) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  const x = (t) => P.l + ((t - t0) / Math.max(1, t1 - t0)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const v = lo + (hi - lo) * f, yy = y(v).toFixed(1);
    return `<line x1="${P.l}" x2="${W - P.r}" y1="${yy}" y2="${yy}" class="cc-grid"/><text x="${P.l - 6}" y="${yy}" class="cc-ax" text-anchor="end" dominant-baseline="middle">${short(v)}</text>`;
  }).join('');
  const path = (i) => series.map((p, j) => `${j ? 'L' : 'M'}${x(p[0]).toFixed(1)},${y(p[i]).toFixed(1)}`).join('');
  const fmt = (t) => { const d = new Date(t); return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}시`; };
  return `<svg class="cash-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="현금 추이">
    ${grid}
    ${lines.map(([i, c, w]) => `<path d="${path(i)}" fill="none" stroke="${c}" stroke-width="${w}" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>`).join('')}
    <text x="${P.l}" y="${H - 6}" class="cc-ax">${fmt(t0)}</text><text x="${W - P.r}" y="${H - 6}" class="cc-ax" text-anchor="end">${fmt(t1)}</text>
  </svg>
  <div class="flow-legend" style="margin-top:8px">${lines.map(([, c, , n]) => `<span><i style="background:${c}"></i>${n}</span>`).join('')}</div>`;
}

/* ---------- 감시 동맹: 돈 쓰임새(추정) */

const SPEND_KIND = {
  buy: ['거래소 구매', 'tag-blue'],
  pay: ['송금', 'tag-yellow'],
  town_deposit: ['마을 금고 입금', 'tag-green'],
  nation_deposit: ['국가 금고 입금', 'tag-green'],
  found: ['마을·국가 창설', 'tag-blue'],
  fee: ['매물 등록 비용', 'tag-purple'],
  tax: ['세금·유지비', 'tag-yellow'],
  shop: ['정가 지출', 'tag-gray'],
  gap: ['공백 기간 지출', 'tag-gray'],
  other: ['기타 지출', 'tag-gray'],
  sell: ['거래소 판매', 'tag-purple'],
  claim: ['땅 확장', 'tag-green'],
};
/* 지출 종류(판매·땅 확장 제외)와 짧은 설명 */
const SPEND_OUT = ['buy', 'pay', 'town_deposit', 'nation_deposit', 'found', 'fee', 'tax', 'shop', 'gap', 'other'];
const SPEND_HELP = {
  buy: '거래소 거래 가격과 금액이 같음',
  pay: '다른 주민 잔고가 같은 금액만큼 늘었음',
  town_deposit: '자기 마을 금고가 같은 금액만큼 늘었음',
  nation_deposit: '자기 국가 금고가 같은 금액만큼 늘었음',
  found: '같은 회차에 새 마을·국가의 시장·지도자가 됨',
  fee: '같은 회차에 거래소에 매물을 새로 올림',
  tax: '마을 주민 대부분의 돈이 한꺼번에 줆 (매일 정산)',
  shop: '소수점 없는 금액 · 서버 상점·명령어 비용 등으로 추정',
  gap: 'PC 가 꺼져 있던 동안 여러 일이 섞여 나눌 수 없음',
  other: '위 어디에도 맞지 않음',
};
const spentSum = (t) => SPEND_OUT.reduce((n, k) => n + (t[k]?.[0] || 0), 0);
/* 이름 없는 바닐라 아이템은 한국어 이름으로 보여준다 */
const ITEM_KO = {
  diamond: '다이아몬드', diamond_block: '다이아몬드 블록', diamond_ore: '다이아몬드 광석', deepslate_diamond_ore: '심층암 다이아몬드 광석',
  netherite_ingot: '네더라이트 주괴', netherite_block: '네더라이트 블록', netherite_scrap: '네더라이트 파편', ancient_debris: '고대 잔해',
  iron_ingot: '철 주괴', iron_block: '철 블록', raw_iron: '철 원석', raw_iron_block: '철 원석 블록', iron_ore: '철광석', deepslate_iron_ore: '심층암 철광석', iron_nugget: '철 조각',
  gold_ingot: '금 주괴', gold_block: '금 블록', raw_gold: '금 원석', raw_gold_block: '금 원석 블록', gold_ore: '금광석', deepslate_gold_ore: '심층암 금광석', nether_gold_ore: '네더 금광석', gold_nugget: '금 조각',
  emerald: '에메랄드', emerald_block: '에메랄드 블록', emerald_ore: '에메랄드 광석', deepslate_emerald_ore: '심층암 에메랄드 광석',
  copper_ingot: '구리 주괴', copper_block: '구리 블록', raw_copper: '구리 원석', raw_copper_block: '구리 원석 블록', copper_ore: '구리 광석',
  coal: '석탄', coal_block: '석탄 블록', coal_ore: '석탄 광석', deepslate_coal_ore: '심층암 석탄 광석',
  redstone: '레드스톤', redstone_block: '레드스톤 블록', redstone_ore: '레드스톤 광석', lapis_lazuli: '청금석', lapis_block: '청금석 블록', lapis_ore: '청금석 광석',
  tnt: 'TNT', gunpowder: '화약',
};
const itemName = (it) => (it.customName ? it.name : ITEM_KO[it.type] || it.name);
// 이름 붙은 커스텀 아이템의 인챈트는 반짝임 표시용이라 숨긴다
const itemLabel = (it) => (it ? `${esc(itemName(it))}${it.amount > 1 ? ` <span class="qty">×${it.amount}</span>` : ''}${it.ench?.length && !it.customName ? ` <span class="muted" style="font-size:12px">(${esc(it.ench.join(', '))})</span>` : ''}` : '');
/* 앞으로 남은 시간: 3시간 뒤 / 2일 뒤 */
function until(ms) {
  if (!ms) return '-';
  const s = (ms - Date.now()) / 1000;
  if (s <= 0) return '마감';
  if (s < 3600) return Math.max(1, Math.floor(s / 60)) + '분 뒤';
  if (s < 86400) return Math.floor(s / 3600) + '시간 뒤';
  return Math.floor(s / 86400) + '일 뒤';
}

function spendEventRow(e) {
  const [label, cls] = SPEND_KIND[e.kind] || [e.kind, 'tag-gray'];
  let detail = '';
  if (e.kind === 'buy') detail = (e.items || [e.item]).map(itemLabel).join(' + ') + (e.from ? ` <span class="muted">← ${esc(e.from)}</span>` : '');
  else if (e.kind === 'sell') detail = itemLabel(e.item);
  else if (e.kind === 'pay') detail = `<span class="arrow">→</span>${e.to.map(lr).join(', ')}${e.toN ? ` <span class="muted">(${esc(e.toN)})</span>` : ''}${e.ambiguous ? ' <span class="muted">· 후보 여럿</span>' : ''}`;
  else if (e.kind === 'town_deposit') detail = lt(e.town);
  else if (e.kind === 'nation_deposit') detail = ln(e.n);
  else if (e.kind === 'found') detail = `${e.what === 'nation' ? '국가' : '마을'} ${e.what === 'nation' ? ln(e.place) : lt(e.place)} 창설`;
  else if (e.kind === 'fee') detail = `매물 ${int(e.listed)}개 등록 <span class="muted">(합계 ${short(e.listedTotal)})</span>`;
  else if (e.kind === 'tax') detail = `${lt(e.town)} <span class="muted">· 주민 대부분 동시 감소</span>`;
  else if (e.kind === 'gap') detail = `<span class="muted">${e.gapMin ? `약 ${e.gapMin >= 60 ? Math.round(e.gapMin / 60) + '시간' : e.gapMin + '분'} 공백 동안` : 'PC 가 꺼진 동안'}</span>`;
  else if (e.kind === 'shop') detail = '<span class="muted">상점·명령어 등 (추정)</span>';
  else if (e.kind === 'claim') detail = `${lt(e.town)} +${int(e.chunks)} 청크${e.amt > 0 ? ` <span class="muted">· 금고 -${short(e.amt)}</span>` : ''}`;
  const who = e.r ? `${head(e.r, 20)}${lr(e.r)}` : lt(e.town);
  const money = e.kind === 'claim' ? '' : `<b class="num ${e.kind === 'sell' ? 'delta up' : ''}">${e.kind === 'sell' ? '+' : '-'}${short(e.amt)}</b>`;
  return `<div class="ev">
    <div class="ev-sub">${who}</div>
    <span class="tag ${cls}">${label}</span>
    <div class="ev-detail">${money} ${detail}</div>
    <time datetime="${new Date(e.t).toISOString()}" title="${esc(fullDate(e.t))}">${ago(e.t)}</time>
  </div>`;
}

function spendSection(sp) {
  if (!sp) return '';
  const kinds = [...SPEND_OUT, 'sell'];
  const cell = (v) => (v && v[1] ? `${gold(v[0])} <span class="muted">· ${int(v[1])}건</span>` : '<span class="muted">-</span>');
  const totalRows = kinds.filter((k) => sp.week[k]?.[1] || ['buy', 'pay', 'sell'].includes(k)).map((k) => `<tr><td><span class="tag ${SPEND_KIND[k][1]}">${SPEND_KIND[k][0]}</span>${SPEND_HELP[k] ? `<div class="sub-note" style="margin-top:3px">${SPEND_HELP[k]}</div>` : ''}</td><td class="r num">${cell(sp.day[k])}</td><td class="r num">${cell(sp.week[k])}</td></tr>`).join('')
    + `<tr><td><span class="tag tag-green">땅 확장</span></td><td class="r num">${sp.day.claim[0] ? `+${int(sp.day.claim[0])} 청크` : '<span class="muted">-</span>'}</td><td class="r num">${sp.week.claim[0] ? `+${int(sp.week.claim[0])} 청크` : '<span class="muted">-</span>'}</td></tr>`;
  const itemsTable = (rows, empty) => (rows.length
    ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>물건</th><th class="r">건수</th><th class="r">개수</th><th class="r">금액</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.name)}</td><td class="r num">${int(r.count)}</td><td class="r num">${int(r.qty)}</td><td class="r num">${gold(r.total)}</td></tr>`).join('')}</tbody></table></div>`
    : `<div class="empty">${empty}</div>`);
  const kindsOf = (by) => Object.entries(by).sort((x, y) => y[1] - x[1]).map(([k, v]) => `${SPEND_KIND[k]?.[0] || k} ${short(v)}`).join(' · ');
  return `
  <section class="card spend-head" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">💸 돈 쓰임새 <span class="tag tag-red">감시</span></h2>
      <div class="card-sub">${sp.since ? `${esc(fullDate(sp.since))}부터 추적 · ` : ''}10분마다 잔고 변화를 거래소 거래·금고·다른 주민 잔고와 금액이 정확히 같은지 맞춰 본 <b>추정</b>입니다. API 가 구매자를 알려주지 않아서 우연히 금액이 같으면 틀릴 수 있습니다.</div></div></div>
    <div class="grid g4" style="margin-bottom:14px">
      ${stat('🔻', '24시간 지출', short(spentSum(sp.day)), gold(spentSum(sp.day)), '아래 지출 종류를 모두 더한 값')}
      ${stat('🔻', '7일 지출', short(spentSum(sp.week)), gold(spentSum(sp.week)), '')}
      ${stat('🛒', '7일 거래소 구매', short(sp.week.buy[0]), gold(sp.week.buy[0]), `${int(sp.week.buy[1])}건`)}
      ${stat('📤', '7일 거래소 판매', short(sp.week.sell[0]), gold(sp.week.sell[0]), `${int(sp.week.sell[1])}건`)}
    </div>
    <div class="table-wrap"><table class="tbl"><thead><tr><th>어디에</th><th class="r">24시간</th><th class="r">7일</th></tr></thead><tbody>${totalRows}</tbody></table></div>
  </section>

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><h2 class="card-title">많이 쓴 사람</h2><span class="pill">7일</span></div>
      ${sp.topSpenders.length ? rankRows(sp.topSpenders, (p) => `${head(p.name, 22)}<span class="rank-name">${lr(p.name)}</span> <span class="muted" style="font-size:12px">${esc(kindsOf(p.by))}</span>`, (p) => gold(p.total)) : '<div class="empty">아직 기록이 없습니다.</div>'}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">거래소에서 산 물건</h2><span class="pill">7일 · 추정</span></div>
      ${itemsTable(sp.bought, '아직 기록이 없습니다.')}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">돈을 받은 사람</h2><span class="pill">7일 · 송금 추정</span></div>
      ${sp.payees.length ? rankRows(sp.payees, (p) => `${head(p.name, 22)}<span class="rank-name">${lr(p.name)}</span> <span class="muted">${esc(p.nation || '무소속')} · ${int(p.count)}번</span>`, (p) => gold(p.total)) : '<div class="empty">아직 기록이 없습니다.</div>'}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">거래소에서 판 물건</h2><span class="pill">7일</span></div>
      ${itemsTable(sp.sold, '아직 기록이 없습니다.')}
    </section>
  </div>

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><h2 class="card-title">지금 거래소에 올린 매물</h2><span class="pill">${sp.listings.length}개</span></div>
      ${sp.listings.length ? `<div class="table-wrap chips-scroll"><table class="tbl"><thead><tr><th>판매자</th><th>물건</th><th class="r">가격</th><th class="r">마감</th></tr></thead><tbody>${sp.listings.map((l) => `<tr><td>${lr(l.seller)}</td><td>${itemLabel(l.item)}</td><td class="r num">${gold(l.price)}</td><td class="r muted">${l.expire ? esc(fullDate(l.expire)) : '-'}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">올린 매물이 없습니다.</div>'}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">땅 확장</h2><span class="pill">7일</span></div>
      ${sp.claims.length ? rankRows(sp.claims, (c) => `<span class="rank-name">${lt(c.town)}</span> <span class="muted">${esc(c.nation)}</span>`, (c) => `+${int(c.chunks)} 청크`) : '<div class="empty">늘어난 땅이 없습니다.</div>'}
    </section>
  </div>

  ${sp.amounts?.length ? `<section class="card" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">자주 나온 금액</h2><div class="card-sub">정가·기타 지출에서 같은 금액이 여러 번 나온 것입니다. 상점 물건 값이나 명령어 비용을 알아보는 데 쓸 수 있습니다.</div></div><span class="pill">7일</span></div>
    <div class="table-wrap"><table class="tbl tbl-lg"><thead><tr><th class="r">금액</th><th class="r">횟수</th><th>종류</th><th>쓴 사람</th></tr></thead><tbody>${sp.amounts.map((a) => `<tr>
      <td class="r num"><b>${gold(a.amt)}</b></td><td class="r num">${int(a.count)}번</td>
      <td><span class="tag ${SPEND_KIND[a.kind][1]} tag-xs">${SPEND_KIND[a.kind][0]}</span></td>
      <td>${a.people.map(lr).join(', ')}</td></tr>`).join('')}</tbody></table></div>
  </section>` : ''}

  <section class="card" style="margin-top:16px">
    <div class="card-head"><h2 class="card-title">최근 돈 흐름</h2><span class="pill">최근 ${sp.recent.length}건</span></div>
    <div class="chips-scroll">${sp.recent.length ? `<div class="ev-list">${sp.recent.map(spendEventRow).join('')}</div>` : '<div class="empty">아직 기록이 없습니다.<br><span class="muted">다음 수집(10분)부터 쌓입니다.</span></div>'}</div>
  </section>`;
}

/* ---------- 관리자: 전략 물자(광물 자원·군수 물자) 거래 */

const CAT_ICON = { mineral: '⛏️', military: '⚔️' };
const unitPrice = (price, units) => (units > 0 ? price / units : null);
const unitFmt = (v) => (v === null || v === undefined ? '<span class="muted">-</span>' : (v >= 100 ? int(v) : (Math.round(v * 100) / 100).toLocaleString('ko-KR')) + 'G');

function sparkline(series) {
  if (!series || series.length < 2) return '<span class="muted" style="font-size:12px">-</span>';
  const W = 110, H = 28, vs = series.map((p) => p[1]);
  let lo = Math.min(...vs), hi = Math.max(...vs);
  if (hi === lo) { hi += 1; lo -= 1; }
  const pts = series.map((p, i) => `${(i / (series.length - 1) * W).toFixed(1)},${(H - 2 - (p[1] - lo) / (hi - lo) * (H - 4)).toFixed(1)}`).join(' ');
  const up = vs[vs.length - 1] >= vs[0];
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-label="일별 평균 단가"><polyline points="${pts}" fill="none" stroke="${up ? 'var(--green)' : 'var(--red)'}" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}

function partyHTML(p, watch) {
  if (!p) return '<span class="unk">미확인</span>';
  const al = p.alliance ? ` <span class="tag ${watch.has(p.alliance) ? 'tag-red' : 'tag-gray'} tag-xs">${esc(p.alliance)}</span>` : '';
  return `${lr(p.name)} <span class="sub-note">${esc(p.nation || '무소속')}</span>${al}`;
}

/* 표 칸 두 줄: 큰 값 + 작은 설명 */
const two = (main, sub) => `<div class="v2">${main}</div>${sub ? `<div class="v2-sub">${sub}</div>` : ''}`;
const catTag = (cat, key) => `<span class="tag ${cat === 'military' ? 'tag-red' : 'tag-yellow'} tag-xs">${esc(key)}</span>`;

async function pageStrategic() {
  const d = await adminData();
  const sv = d.strategic;
  if (!sv) return { html: '<section class="card"><div class="empty">전략 물자 데이터가 아직 없습니다. 다음 수집(10분) 뒤에 다시 열어 주세요.</div></section>', title: '전략 물자' };
  const watch = new Set(d.rows.filter((a) => a.watch).map((a) => a.name));
  const q = currentRoute().query;
  const sel = q.get('item') || '';
  const watchOnly = q.get('watch') === '1';
  const link = (key, w = watchOnly) => {
    const p = new URLSearchParams();
    if (key) p.set('item', key);
    if (w) p.set('watch', '1');
    const s = p.toString();
    return `#/admin/strategic${s ? '?' + s : ''}`;
  };
  const isWatch = (e) => watch.has(e.seller?.alliance) || watch.has(e.buyer?.alliance) || (e.buyerCandidates || []).some((p) => watch.has(p.alliance));
  const keysText = (keys) => Object.entries(keys).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k, n]) => `${esc(k)} ${n}`).join(' · ');
  const byKey = Object.fromEntries(sv.items.map((i) => [i.key, i]));

  /* 위쪽 요약 */
  const now = Date.now();
  const week = sv.recent.filter((e) => now - e.t <= 7 * 86400000);
  const weekTotal = week.reduce((n, e) => n + e.price, 0);
  const watchWeek = week.filter(isWatch);
  const sellerKnown = week.filter((e) => e.seller).length;
  const pct = (n) => (sv.weekCount ? Math.round((n / sv.weekCount) * 100) : 0);
  const watchListings = sv.listings.filter((l) => watch.has(l.alliance));
  const stats = `<div class="grid g4" style="margin-top:16px">
    ${stat('📦', '7일 거래', `${int(sv.weekCount)}건`, gold(weekTotal), `거래액 ${gold(weekTotal)}`)}
    ${stat('🚨', '감시 동맹 관련', `${int(watchWeek.length)}건`, '', watchWeek.length ? `거래액 ${gold(watchWeek.reduce((n, e) => n + e.price, 0))}` : '7일 동안 확인된 거래 없음')}
    ${stat('🔍', '산 사람 확인', `${pct(sv.weekBuyerKnown)}%`, '', `판 사람 확인 ${pct(sellerKnown)}%`)}
    ${stat('🏷️', '지금 매물', `${int(sv.listings.length)}개`, '', `감시 동맹 매물 ${int(watchListings.length)}개`)}
  </div>`;

  /* 품목 고르기 */
  const chip = (key, label, n, on) => `<a class="fchip${on ? ' on' : ''}${n === 0 ? ' dim' : ''}" href="${link(on ? '' : key)}">${label}${n !== undefined ? `<b>${n}</b>` : ''}</a>`;
  const filterBar = `<section class="card filter-card" style="margin-top:16px">
    <div class="fbar"><span class="fbar-k">보기</span>
      <a class="fchip${!sel ? ' on' : ''}" href="${link('')}">전체</a>
      <a class="fchip watch${watchOnly ? ' on' : ''}" href="${link(sel, !watchOnly)}">🚨 감시 동맹만</a></div>
    ${sv.categories.map((c) => `<div class="fbar"><span class="fbar-k">${CAT_ICON[c.key] || ''} ${esc(c.label)}</span>
      ${c.items.map((k) => chip(k, esc(k), byKey[k]?.week.count || 0, sel === k)).join('')}</div>`).join('')}
  </section>`;

  /* 품목별 표 */
  const itemTables = sv.categories.map((c) => {
    const rows = sv.items.filter((i) => i.cat === c.key && (!sel || i.key === sel));
    const none = c.items.filter((k) => !byKey[k]?.week.count);
    if (sel && !rows.length && !c.items.includes(sel)) return '';
    const unitName = c.key === 'mineral' ? '주괴' : '개';
    const body = rows.map((i) => `<tr class="${sel === i.key ? 'row-on' : ''}">
        <td><a class="lk item-k" href="${link(sel === i.key ? '' : i.key)}">${esc(i.key)}</a></td>
        <td class="r num hide-sm">${i.day.count ? two(`${int(i.day.count)}건`, gold(i.day.total)) : '<span class="muted">-</span>'}</td>
        <td class="r num">${i.week.count ? two(`${int(i.week.count)}건`, gold(i.week.total)) : '<span class="muted">-</span>'}</td>
        <td class="r num hide-sm">${int(i.week.units)}<span class="unit"> ${unitName}</span></td>
        <td class="r num">${two(`<b class="price">${unitFmt(i.unitWeek)}</b>`, i.unitDay ? `오늘 ${unitFmt(i.unitDay)}` : '')}</td>
        <td class="hide-sm">${sparkline(i.series)}</td>
        <td class="r">${two(ago(i.last.t), gold(i.last.price))}</td></tr>`).join('');
    return `<section class="card" style="margin-top:16px">
      <div class="card-head"><h2 class="card-title">${CAT_ICON[c.key] || ''} ${esc(c.label)}</h2><span class="pill">7일 ${int(rows.reduce((n, i) => n + i.week.count, 0))}건</span></div>
      ${rows.length ? `<div class="table-wrap"><table class="tbl tbl-lg"><thead><tr><th>품목</th><th class="r hide-sm">24시간</th><th class="r">7일</th><th class="r hide-sm">7일 수량</th><th class="r">${unitName}당 단가</th><th class="hide-sm">30일 추이</th><th class="r">최근 거래</th></tr></thead>
      <tbody>${body}</tbody></table></div>` : `<div class="empty">${sel ? `${esc(sel)} 거래가 아직 없습니다.` : '아직 거래가 없습니다.'}</div>`}
      ${!sel && none.length && rows.length ? `<div class="none-line">7일 거래 없음: ${none.map(esc).join(', ')}</div>` : ''}
      ${c.key === 'mineral' && rows.length ? '<div class="none-line">단가는 주괴 1개 기준입니다. 블록은 9개, 조각은 1/9개로 셉니다.</div>' : ''}
    </section>`;
  }).join('');

  const groupTable = (rows, label, isAlliance) => (rows.length ? `<div class="table-wrap"><table class="tbl tbl-lg"><thead><tr><th>${label}</th><th class="r">산 것</th><th class="r">판 것</th><th class="hide-sm">주요 품목</th></tr></thead><tbody>${rows.map((g) => `<tr class="${isAlliance && watch.has(g.name) ? 'row-watch' : ''}">
      <td>${isAlliance ? `${la(g.name)}${watch.has(g.name) ? ' <span class="tag tag-red tag-xs">감시</span>' : ''}` : ln(g.name)}</td>
      <td class="r num">${g.buy[0] ? two(`${int(g.buy[0])}건`, gold(g.buy[1])) : '<span class="muted">-</span>'}</td>
      <td class="r num">${g.sell[0] ? two(`${int(g.sell[0])}건`, gold(g.sell[1])) : '<span class="muted">-</span>'}</td>
      <td class="sub-note hide-sm">${keysText(g.keys)}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">아직 확인된 거래가 없습니다.</div>');

  const partyRank = (rows) => (rows.length ? rankRows(rows, (p) => `${head(p.name, 22)}<span class="rank-name">${partyHTML(p, watch)}<div class="sub-note">${keysText(p.keys)}</div></span>`, (p) => two(gold(p.total), `${p.count}건`)) : '<div class="empty">아직 확인된 거래가 없습니다.</div>');

  /* 최근 거래·매물 */
  const recent = sv.recent.filter((e) => (!sel || e.key === sel) && (!watchOnly || isWatch(e)));
  const listings = sv.listings.filter((l) => (!sel || l.key === sel) && (!watchOnly || watch.has(l.alliance)));
  const recentHTML = recent.length ? `<div class="table-wrap chips-scroll scroll-lg"><table class="tbl tbl-lg sticky"><thead><tr><th>언제</th><th>물건</th><th class="r">가격</th><th class="r hide-sm">단가</th><th>판 사람</th><th>산 사람 <span class="th-note">(추정)</span></th></tr></thead><tbody>${recent.slice(0, 200).map((e) => `<tr class="${isWatch(e) ? 'row-watch' : ''}">
      <td class="sub-note" title="${esc(fullDate(e.t))}">${ago(e.t)}</td>
      <td>${catTag(e.cat, e.key)} ${itemLabel(e.item)}</td>
      <td class="r num"><b>${gold(e.price)}</b></td>
      <td class="r num hide-sm">${unitFmt(unitPrice(e.price, e.units))}</td>
      <td>${partyHTML(e.seller, watch)}</td>
      <td>${e.buyer ? partyHTML(e.buyer, watch) : e.buyerCandidates ? `<span class="sub-note">후보 </span>${e.buyerCandidates.map((p) => partyHTML(p, watch)).join(', ')}` : partyHTML(null)}</td></tr>`).join('')}</tbody></table></div>`
    : `<div class="empty">${watchOnly ? '감시 동맹이 낀 거래가 아직 없습니다.' : '아직 기록된 거래가 없습니다.'}<br><span class="muted">10분마다 새 거래를 확인합니다.</span></div>`;

  const listingHTML = listings.length ? `<div class="table-wrap chips-scroll scroll-lg"><table class="tbl tbl-lg sticky"><thead><tr><th>물건</th><th>판매자</th><th class="r">가격</th><th class="r hide-sm">단가</th><th class="r">마감</th></tr></thead><tbody>${listings.map((l) => `<tr class="${watch.has(l.alliance) ? 'row-watch' : ''}">
      <td>${catTag(l.cat, l.key)} ${itemLabel(l.item)}</td>
      <td>${partyHTML({ name: l.seller, nation: l.nation, alliance: l.alliance }, watch)}</td>
      <td class="r num"><b>${gold(l.price)}</b></td><td class="r num hide-sm">${unitFmt(unitPrice(l.price, l.units))}</td>
      <td class="r sub-note" title="${l.expire ? esc(fullDate(l.expire)) : ''}">${until(l.expire)}</td></tr>`).join('')}</tbody></table></div>`
    : `<div class="empty">${watchOnly ? '감시 동맹이 올린 매물이 없습니다.' : '지금 올라온 매물이 없습니다.'}</div>`;

  const legend = '<div class="legend-line"><span><i class="lg-watch"></i>감시 동맹이 낀 거래</span><span><span class="unk">미확인</span> 누구인지 알아내지 못함</span></div>';
  const html = `
  <section class="hero"><h1>전략 물자 거래</h1>
    <p>광물 자원과 군수 물자의 거래소 거래만 모았습니다.${sv.since ? ` ${esc(fullDate(sv.since))}부터 기록합니다.` : ''}</p>
  </section>
  ${stats}
  ${filterBar}
  ${(sel || watchOnly) ? `<div class="filter-now">${sel ? `<span class="tag tag-blue">${esc(sel)}</span>` : ''}${watchOnly ? '<span class="tag tag-red">감시 동맹만</span>' : ''} 보는 중 · <a class="lk" href="#/admin/strategic">모두 보기</a></div>` : ''}
  ${itemTables}
  <section class="card" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">최근 거래</h2><div class="card-sub">판 사람은 사라진 매물로, 산 사람은 거래 가격만큼 잔고가 준 사람으로 추정합니다. 금액이 우연히 겹치면 틀릴 수 있습니다.</div></div><span class="pill">${recent.length}건</span></div>
    ${legend}
    ${recentHTML}
  </section>
  <section class="card" style="margin-top:16px">
    <div class="card-head"><h2 class="card-title">지금 올라온 매물</h2><span class="pill">${listings.length}개 · 단가 싼 순</span></div>
    ${listingHTML}
  </section>
  <div class="grid g2" style="margin-top:16px">
    <section class="card"><div class="card-head"><h2 class="card-title">동맹체별</h2><span class="pill">7일</span></div>${groupTable(sv.alliances, '동맹체', true)}</section>
    <section class="card"><div class="card-head"><h2 class="card-title">국가별</h2><span class="pill">7일</span></div>${groupTable(sv.nations.slice(0, 15), '국가', false)}</section>
    <section class="card"><div class="card-head"><h2 class="card-title">많이 산 사람</h2><span class="pill">7일 · 추정</span></div>${partyRank(sv.buyers)}</section>
    <section class="card"><div class="card-head"><h2 class="card-title">많이 판 사람</h2><span class="pill">7일</span></div>${partyRank(sv.sellers)}</section>
  </div>`;
  return { html, title: '전략 물자' };
}

/* 비율 막대: 값/최대값 */
const share = (v, max) => `<div class="share"><i style="width:${max > 0 ? Math.max(2, Math.round((v / max) * 100)) : 0}%"></i></div>`;

async function pageAlliances() {
  const d = await api('alliances');
  const rows = d.rows;
  const maxAssets = Math.max(0, ...rows.map((a) => a.assets));
  const editHelp = ALLIANCE_FILE_HELP;
  const cards = rows.map((a) => `
    <a class="card alliance-card" href="#/admin/alliance/${enc(a.name)}">
      <div class="card-head"><h2 class="card-title">${esc(a.name)}${a.watch ? ' <span class="tag tag-red">감시</span>' : ''}</h2><span class="pill">${a.count}개국</span></div>
      ${a.spend ? `<div class="card-sub" style="margin:-6px 0 10px">💸 24시간 지출(추정) ${short(spentSum(a.spend.day))}</div>` : ''}
      ${a.note ? `<div class="card-sub" style="margin:-6px 0 10px">${esc(a.note)}</div>` : ''}
      <div class="alliance-big"><span class="num">${short(a.assets)}</span><span class="muted">총 자산</span><span class="alliance-delta">24시간 ${delta(a.change?.['24h']?.d[0])}</span></div>
      ${share(a.assets, maxAssets)}
      <div class="alliance-meta">
        <span>${dot(a.online > 0)}접속 <b class="num">${int(a.online)}</b>명</span>
        <span>주민 <b class="num">${int(a.members)}</b>명</span>
        <span>국고 <b class="num">${short(a.nationBank)}</b></span>
      </div>
      <div class="alliance-flags">${a.nations.map((n) => `<span class="chip">${esc(n.name)}</span>`).join('')}</div>
    </a>`);
  const table = `
    <div class="table-wrap"><table class="tbl"><thead><tr><th>#</th><th>동맹체</th><th class="r">국가</th><th class="r">주민</th><th class="r">접속</th><th class="r">국고 합계</th><th class="r">마을 금고</th><th class="r">주민 잔고</th><th class="r">총 자산</th><th class="r">24시간</th><th class="r">7일</th></tr></thead>
    <tbody>${[...rows].sort((x, y) => y.assets - x.assets).map((a, i) => `<tr><td class="num muted">${i + 1}</td><td>${la(a.name)}</td>
      <td class="r num">${a.count}</td><td class="r num">${int(a.members)}</td><td class="r num">${int(a.online)}</td>
      <td class="r num">${gold(a.nationBank)}</td><td class="r num">${gold(a.townBank)}</td><td class="r num">${gold(a.residentCash)}</td><td class="r num"><b>${gold(a.assets)}</b></td>
      <td class="r num">${delta(a.change?.['24h']?.d[0])}</td><td class="r num">${delta(a.change?.['7d']?.d[0])}</td></tr>`).join('')}</tbody></table></div>`;
  const detected = d.detected || [];
  const html = `
  <section class="hero"><h1>동맹체 현황</h1><p>${ago(d.fetchedAt)} 기준 · ${editHelp}</p></section>
  ${rows.length ? `
  <div class="grid g3">${cards.join('')}</div>
  <section class="card" style="margin-top:16px">
    <div class="card-head"><h2 class="card-title">동맹체 비교</h2><span class="card-sub">총 자산 = 국고 + 마을 금고 + 주민 잔고</span></div>
    ${table}
  </section>` : `<section class="card"><div class="empty">아직 정한 동맹체가 없습니다.<br><span class="muted">${editHelp}</span></div></section>`}
  <section class="card" style="margin-top:16px">
    <div class="card-head"><div><h2 class="card-title">게임 안 동맹 관계</h2><div class="card-sub">서로 동맹으로 등록한 국가끼리 이은 무리입니다. 동맹체를 정할 때 참고하세요.</div></div></div>
    ${detected.length ? detected.map((g) => `<div class="chips" style="margin-bottom:10px">${g.map((n) => `<span class="chip">${ln(n)}</span>`).join('')}</div>`).join('') : '<div class="empty">서로 동맹인 국가가 없습니다.</div>'}
  </section>`;
  return { html, title: '동맹체' };
}

async function pageAlliance(name) {
  const a = await api('alliance?name=' + enc(name));
  const maxAssets = Math.max(0, ...a.nations.map((n) => n.assets));
  const nationRows = a.nations.map((n, i) => `<tr><td class="num muted">${i + 1}</td><td>${ln(n.name)}</td><td>${lr(n.leader)}</td>
    <td class="r num">${int(n.members)}</td><td class="r num">${n.online ? `<span style="color:var(--green)">${int(n.online)}</span>` : '0'}</td><td class="r num">${int(n.towns)}</td>
    <td class="r num">${gold(n.balance)}</td><td class="r num">${gold(n.residentCash)}</td><td class="r num"><b>${gold(n.assets)}</b>${share(n.assets, maxAssets)}</td>
    <td class="r num">${delta(n.change?.['24h']?.[0])}</td><td class="r num">${delta(n.change?.['7d']?.[0])}</td></tr>`);
  const periods = Object.keys(PERIOD_LABEL);
  const changeRows = periods.map((k) => {
    const c = a.change?.[k];
    return `<tr><td>${PERIOD_LABEL[k]}${c ? ` <span class="muted" style="font-size:12px">(${ago(c.since)}부터)</span>` : ''}</td>
      ${[0, 1, 2, 3].map((i) => `<td class="r num">${delta(c ? c.d[i] : null, true)}</td>`).join('')}</tr>`;
  });
  const byNation = {};
  for (const r of a.onlineMembers) (byNation[r.nation || ''] ||= []).push(r);
  const onlineHTML = a.onlineMembers.length
    ? Object.entries(byNation).sort((x, y) => y[1].length - x[1].length).map(([nat, list]) => `
      <div class="box-k" style="margin:4px 0 8px">${nat ? ln(nat) : '<span class="muted">무소속</span>'} <span class="tag tag-green">${list.length}</span></div>
      <div class="chips" style="margin-bottom:12px">${list.map((r) => `<a class="chip" href="#/resident/${enc(r.name)}" title="${esc(r.town || '')}">${head(r.name, 18)}${esc(r.name)}</a>`).join('')}</div>`).join('')
    : '<div class="empty">지금 접속한 사람이 없습니다.</div>';
  const chipList = (list) => (list.length ? `<div class="chips">${list.map((x) => `<span class="chip">${ln(x)}</span>`).join('')}</div>` : '<span class="muted">없음</span>');

  const html = `
  <nav class="crumbs"><a href="#/admin">동맹체 현황</a>›<b>${esc(a.name)}</b></nav>

  <section class="card">
    <div class="profile">
      ${letterAvatar(a.name, 'nation')}
      <div class="profile-main">
        <div class="profile-title">
          <h1>${esc(a.name)}</h1>
          <div class="badges">
            <span class="tag tag-blue">${a.count}개국</span>
            ${a.watch ? '<span class="tag tag-red">감시 · 돈 쓰임새 추적 중</span>' : ''}
            ${a.online ? `<span class="tag tag-green">● ${int(a.online)}명 접속 중</span>` : '<span class="tag tag-gray">접속자 없음</span>'}
          </div>
        </div>
        ${a.note ? `<div class="muted" style="margin-top:6px">${esc(a.note)}</div>` : ''}
        <div class="facts">
          ${fact('국가 수', `${a.count}개`)}
          ${fact('마을 수', `${int(a.towns)}개`)}
          ${fact('주민 수', `${int(a.members)}명`)}
          ${fact('접속 중', `${int(a.online)}명`)}
          ${fact('총 클레임', `<span class="num">${int(a.claims)}</span> 청크`)}
        </div>
      </div>
    </div>
  </section>

  ${a.missing.length ? `<section class="card warn-card" style="margin-top:16px">서버에서 찾지 못한 국가: ${a.missing.map(esc).join(', ')} <span class="muted">· 이름이 바뀌었거나 해체되었을 수 있습니다. PC 의 alliances.json 을 확인해 주세요.</span></section>` : ''}

  <div class="grid g4" style="margin-top:16px">
    ${stat('💎', '총 자산', short(a.assets), gold(a.assets), '국고 + 마을 금고 + 주민 잔고')}
    ${stat('🏦', '국고 합계', short(a.nationBank), gold(a.nationBank), `국가 평균 ${short(a.count ? a.nationBank / a.count : 0)}`)}
    ${stat('🏘️', '마을 금고 합계', short(a.townBank), gold(a.townBank), `마을 평균 ${short(a.towns ? a.townBank / a.towns : 0)}`)}
    ${stat('👥', '주민 잔고 합계', short(a.residentCash), gold(a.residentCash), `1인 평균 ${short(a.members ? a.residentCash / a.members : 0)}`)}
  </div>

  <section class="card" style="margin-top:16px">
    <div class="card-head"><h2 class="card-title">소속 국가</h2><span class="pill">${a.count}개국</span></div>
    <div class="table-wrap"><table class="tbl"><thead><tr><th>#</th><th>국가</th><th>지도자</th><th class="r">주민</th><th class="r">접속</th><th class="r">마을</th><th class="r">국고</th><th class="r">주민 잔고</th><th class="r">총 자산</th><th class="r">24시간</th><th class="r">7일</th></tr></thead>
    <tbody>${nationRows.join('')}</tbody></table></div>
  </section>

  ${spendSection(a.spend)}

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><div><h2 class="card-title">현금 변화</h2><div class="card-sub">지금 값 − 그때 값</div></div></div>
      <div class="table-wrap"><table class="tbl"><thead><tr><th>기간</th><th class="r">총 자산</th><th class="r">국고</th><th class="r">마을 금고</th><th class="r">주민 잔고</th></tr></thead>
      <tbody>${changeRows.join('')}</tbody></table></div>
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">최근 7일 추이</h2></div>
      ${cashChart(a.series)}
    </section>
  </div>

  <div class="split">
    <section class="card">
      <div class="card-head"><h2 class="card-title">접속 중인 사람</h2><span class="pill">${a.onlineMembers.length}명</span></div>
      ${onlineHTML}
    </section>
    <div class="stack">
      <section class="card">
        <div class="card-head"><h2 class="card-title">동맹체 부자 순위</h2></div>
        ${rankRows(a.topResidents.slice(0, 10), (r) => `${head(r.name, 22)}<span class="rank-name">${lr(r.name)}</span> <span class="muted">${esc(r.nation || '')}</span>`, (r) => gold(r.balance))}
      </section>
      <section class="card">
        <div class="card-head"><h2 class="card-title">외교</h2></div>
        <div class="box-k" style="margin-bottom:8px">동맹체 밖 동맹국 <span class="tag tag-green">${a.outsideAllies.length}</span></div>
        ${chipList(a.outsideAllies)}
        <div class="box-k" style="margin:16px 0 8px">적대국 <span class="tag tag-red">${a.enemies.length}</span></div>
        ${chipList(a.enemies)}
      </section>
    </div>
  </div>

  <section class="card" style="margin-top:16px">
    <div class="card-head"><h2 class="card-title">외교·지도부 변화</h2><span class="pill">최근 ${a.events.length}건</span></div>
    <div class="chips-scroll">${eventList(a.events, '기록된 변화가 없습니다')}</div>
  </section>`;
  return { html, title: a.name };
}

/* ---------------------------------------------------------------- 페이지: 주민 */

function topPct(rank, total) {
  const p = Math.max(0.01, (rank / Math.max(1, total)) * 100);
  return p < 1 ? p.toFixed(2) : p < 10 ? p.toFixed(1) : String(Math.round(p));
}

async function pageResident(name) {
  const d = await api('resident?name=' + enc(name));
  const r = d.resident, b = d.brief;
  const styled = r.title || r.surname;
  const html = `
  <nav class="crumbs"><a href="#/">대시보드</a>›${r.nation ? `<a href="#/nation/${enc(r.nation)}">${esc(r.nation)}</a>›` : ''}${r.town ? `<a href="#/town/${enc(r.town)}">${esc(r.town)}</a>›` : ''}<b>${esc(r.name)}</b></nav>

  <section class="card">
    <div class="profile">
      <div class="avatar img"><img src="https://mc-heads.net/avatar/${enc(r.name)}/112" alt="" onerror="this.style.visibility='hidden'"></div>
      <div class="profile-main">
        <div class="profile-title">
          <h1>${esc(r.name)}</h1>
          <div class="badges">
            ${b.online ? '<span class="tag tag-green">● 접속 중</span>' : `<span class="tag tag-gray">오프라인 · ${ago(r.lastOnline)}</span>`}
          </div>
        </div>
        ${styled ? `<div style="margin-top:6px;font-weight:600" title="${esc(mcPlain(r.title) + ' ' + r.name + ' ' + mcPlain(r.surname))}">${mc(r.title)} <span class="muted">${esc(r.name)}</span> ${mc(r.surname)}</div>` : ''}
        <div class="facts">
          ${fact('마을', lt(r.town))}
          ${fact('국가', ln(r.nation))}
          ${fact('잔고', `<span class="num">${gold(r.balance)}</span>`)}
          ${fact('잔고 순위', d.balanceRank ? `#${int(d.balanceRank)} <span class="muted">/ ${short(d.totalResidents)} · 상위 ${topPct(d.balanceRank, d.totalResidents)}%</span>` : '-')}
          ${fact('마을 랭크', esc(r.townRanks) || '<span class="muted">없음</span>')}
          ${fact('국가 랭크', esc(r.nationRanks) || '<span class="muted">없음</span>')}
        </div>
      </div>
    </div>
  </section>

  <div class="grid g2" style="margin-top:16px">
    <section class="card">
      <div class="card-head"><h2 class="card-title">기본 정보</h2></div>
      ${kv('첫 접속', esc(fullDate(r.registered)))}
      ${kv('마지막 접속', b.online ? '<span style="color:var(--green)">지금 접속 중</span>' : esc(fullDate(r.lastOnline)))}
      ${kv('마을 가입일', r.town && r.joinedTownAt ? esc(fullDate(r.joinedTownAt)) : '-')}
      ${d.town ? kv('소속 마을 규모', `${int(d.town.members)}명 · ${int(d.town.claims)} 청크`) : ''}
      ${kv('UUID', `<span class="mono" style="font-size:12px">${esc(r.uuid || '-')}</span>`)}
      <div class="card-head" style="margin:18px 0 10px"><h2 class="card-title">친구</h2><span class="pill">${d.friends.length}명</span></div>
      ${d.friends.length ? `<div class="chips">${d.friends.map((f) => `<a class="chip" href="#/resident/${enc(f)}">${head(f, 18)}${esc(f)}</a>`).join('')}</div>` : '<div class="muted">등록된 친구가 없습니다.</div>'}
    </section>
    <section class="card">
      <div class="card-head"><h2 class="card-title">활동 기록</h2><span class="pill">최근 ${d.events.length}건</span></div>
      <div class="chips-scroll">${eventList(d.events, '기록된 활동이 없습니다')}</div>
    </section>
  </div>`;
  return { html, title: r.name };
}

/* ---------------------------------------------------------------- 라우터 */

const routes = [
  [/^\/$/, pageDashboard],
  [/^\/rankings\/?$/, pageRankings],
  [/^\/online\/?$/, pageOnline],
  [/^\/activity\/?$/, pageActivity],
  [/^\/diplomacy\/?$/, pageDiplomacy],
  [/^\/town\/([^/]+)\/?$/, pageTown],
  [/^\/nation\/([^/]+)\/?$/, pageNation],
  [/^\/resident\/([^/]+)\/?$/, pageResident],
  [/^\/admin\/?$/, () => adminGate(pageAlliances)],
  [/^\/admin\/alliance\/([^/]+)\/?$/, (name) => adminGate(() => pageAlliance(name))],
  [/^\/admin\/strategic\/?$/, () => adminGate(pageStrategic)],
];

const stateHTML = (title, body, loader = false) =>
  `<div class="state">${loader ? '<div class="loader"></div>' : ''}<h2>${title}</h2><p>${body}</p></div>`;

let renderSeq = 0, retryTimer;

async function route(opts = {}) {
  const seq = ++renderSeq;
  clearTimeout(retryTimer);
  const path = currentRoute().path;
  $$('[data-nav]').forEach((a) => {
    const n = a.dataset.nav;
    a.classList.toggle('active', n === '/' ? path === '/' : path.startsWith(n));
  });
  closeMenu();
  hideSearch();

  let found = null;
  for (const [re, fn] of routes) {
    const m = path.match(re);
    if (m) { found = [fn, m.slice(1).map((x) => { try { return decodeURIComponent(x); } catch { return x; } })]; break; }
  }
  const runCleanups = () => { cleanups.forEach((f) => f()); cleanups = []; };
  if (!found) {
    runCleanups();
    app.innerHTML = stateHTML('페이지를 찾을 수 없습니다', '<a class="btn" href="#/">대시보드로</a>');
    document.title = 'PE Atlas';
    return;
  }
  if (!opts.keepScroll) app.innerHTML = stateHTML('불러오는 중…', '', true);
  try {
    const page = await found[0](...found[1]);
    if (seq !== renderSeq) return;
    runCleanups();
    const y = window.scrollY;
    app.innerHTML = page.html;
    document.title = page.title ? `${page.title} · PE Atlas` : 'PE Atlas';
    shownVersion = dataVersion;
    $('#fresh').hidden = true;
    page.mount?.();
    if (opts.keepScroll) window.scrollTo(0, y);
  } catch (e) {
    if (seq !== renderSeq) return;
    runCleanups();
    if (e.status === 503) {
      app.innerHTML = stateHTML('데이터 수집 중', esc(e.message) + '<br><span class="muted">준비되면 자동으로 다시 불러옵니다.</span>', true);
      retryTimer = setTimeout(() => route(), 5000);
    } else if (e.status === 404) {
      app.innerHTML = stateHTML('찾을 수 없습니다', esc(e.message) + '<br><span class="muted">이름이 바뀌었거나 해체되었을 수 있습니다. 위 검색창으로 찾아보세요.</span>');
    } else {
      app.innerHTML = stateHTML('불러오지 못했습니다', esc(e.message) + '<br><br><button class="btn" onclick="route()">다시 시도</button>');
    }
  }
}

/* 주소는 #/town/이름 형태(해시 라우팅)라 GitHub Pages 같은 정적 호스팅에서도 새로고침과 공유가 된다. */
function currentRoute() {
  const h = location.hash.replace(/^#/, '') || '/';
  const i = h.indexOf('?');
  return { path: i < 0 ? h : h.slice(0, i), query: new URLSearchParams(i < 0 ? '' : h.slice(i + 1)) };
}

function navigate(href) {
  const target = href.startsWith('#') ? href : '#' + href;
  if (location.hash === target || (target === '#/' && !location.hash)) return route({ keepScroll: true });
  location.hash = target; // hashchange 에서 route() 가 실행된다
}

window.addEventListener('hashchange', () => {
  window.scrollTo(0, 0);
  route();
});

/* ---------------------------------------------------------------- 모바일 메뉴 */

const nav = $('#nav'), menuBtn = $('#menu-btn');
function closeMenu() { nav.classList.remove('open'); menuBtn.setAttribute('aria-expanded', 'false'); }
menuBtn.onclick = () => {
  const open = !nav.classList.contains('open');
  nav.classList.toggle('open', open);
  menuBtn.setAttribute('aria-expanded', String(open));
};

/* ---------------------------------------------------------------- 검색 */

const sInput = $('#search-input'), sBox = $('#search-results');
let sTimer, sSeq = 0, sIdx = -1;

function hideSearch() { sBox.hidden = true; sIdx = -1; }
function searchItems() { return $$('.sr-item', sBox); }
function highlight(i) {
  const items = searchItems();
  sIdx = items.length ? (i + items.length) % items.length : -1;
  items.forEach((el, j) => el.classList.toggle('active', j === sIdx));
  items[sIdx]?.scrollIntoView({ block: 'nearest' });
}

async function doSearch() {
  const q = sInput.value.trim();
  if (!q) return hideSearch();
  const my = ++sSeq;
  let d;
  try { d = await api('search?q=' + enc(q)); } catch (e) { d = null; }
  if (my !== sSeq) return;
  if (!d) { sBox.innerHTML = '<div class="sr-empty">검색할 수 없습니다. 데이터 수집이 끝나면 다시 시도해 주세요.</div>'; sBox.hidden = false; return; }
  const group = (label, items, fn) => (items.length ? `<div class="sr-group">${label}</div>${items.map(fn).join('')}` : '');
  const html =
    group('플레이어', d.residents, (r) => `<a class="sr-item" href="#/resident/${enc(r.name)}">${r.online ? dot(true) : ''}${head(r.name, 22)}<span>${esc(r.name)}</span><span class="sr-sub">${esc([r.town, r.nation].filter(Boolean).join(' · ') || '무소속')}</span></a>`) +
    group('마을', d.towns, (t) => `<a class="sr-item" href="#/town/${enc(t.name)}"><span aria-hidden="true">🏘️</span><span>${esc(t.name)}</span><span class="sr-sub">${int(t.members)}명${t.nation ? ' · ' + esc(t.nation) : ''}</span></a>`) +
    group('국가', d.nations, (n) => `<a class="sr-item" href="#/nation/${enc(n.name)}"><span aria-hidden="true">🏛️</span><span>${esc(n.name)}</span><span class="sr-sub">${int(n.members)}명 · ${n.towns}마을</span></a>`);
  sBox.innerHTML = html || `<div class="sr-empty">‘${esc(q)}’에 맞는 결과가 없습니다.</div>`;
  sBox.hidden = false;
  sIdx = -1;
}

sInput.addEventListener('input', () => { clearTimeout(sTimer); sTimer = setTimeout(doSearch, 160); });
sInput.addEventListener('focus', () => { if (sInput.value.trim() && sBox.innerHTML) sBox.hidden = false; });
sInput.addEventListener('blur', () => setTimeout(hideSearch, 120));
sBox.addEventListener('mousedown', (e) => e.preventDefault()); // 클릭 전에 blur 로 닫히지 않게
sBox.addEventListener('click', () => { sInput.value = ''; sInput.blur(); hideSearch(); });
sInput.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown') { e.preventDefault(); if (sBox.hidden) doSearch(); else highlight(sIdx + 1); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); highlight(sIdx - 1); }
  else if (e.key === 'Escape') { hideSearch(); sInput.blur(); }
  else if (e.key === 'Enter') {
    e.preventDefault();
    const items = searchItems();
    const target = items[sIdx] || items[0];
    if (target) { navigate(target.getAttribute('href')); sInput.value = ''; sInput.blur(); }
  }
});
document.addEventListener('keydown', (e) => {
  if (e.key === '/' && document.activeElement !== sInput && !/input|textarea/i.test(document.activeElement?.tagName)) {
    e.preventDefault();
    sInput.focus();
  }
});

/* ---------------------------------------------------------------- 하단 상태 */

let shownVersion = ''; // 지금 화면을 그린 데이터의 수집 시각
const STALE_MS = 30 * 60 * 1000;

/* 수집이 오래 멈췄으면(수집하는 PC 가 모두 꺼짐) 위쪽에 알린다. */
function showStale(fetchedAt) {
  const bar = $('#stale');
  if (!fetchedAt || Date.now() - fetchedAt < STALE_MS) { bar.hidden = true; return; }
  bar.innerHTML = `<div class="container">⚠️ 마지막 수집이 <b>${esc(ago(fetchedAt))}</b>입니다. 수집하는 PC 가 모두 꺼져 있으면 갱신이 멈추고, 켜지면 자동으로 이어집니다.</div>`;
  bar.hidden = false;
}

async function updateStatus() {
  try {
    statusCache = await api('status');
    const el = $('#footer-status');
    if (!statusCache.ready) el.textContent = '첫 데이터 수집 중…';
    else el.textContent = `마지막 갱신 ${ago(statusCache.fetchedAt)}${statusCache.lastError ? ' · 최근 수집 오류 있음' : ''}`;
    showStale(statusCache.fetchedAt);
    if (shownVersion && dataVersion !== shownVersion) $('#fresh').hidden = false;
  } catch {
    $('#footer-status').textContent = '데이터 상태를 확인하지 못했습니다';
  }
}

$('#fresh').onclick = () => {
  $('#fresh').hidden = true;
  route({ keepScroll: true });
};

updateStatus().finally(() => route());
setInterval(updateStatus, 60000);
