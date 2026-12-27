#!/usr/bin/env python3
"""
PE Atlas 지금 업데이트: 예약 작업을 바로 실행하고, 진행 과정을 브라우저 화면(사이트와 같은 디자인)으로 보여준다.

- 이 PC 안에서만 열리는 작은 화면 서버(127.0.0.1)를 띄우고 기본 브라우저로 연다.
- 이미 수집이 진행 중이면 새로 시작하지 않고 그 진행을 보여준다.
- 올리기가 끝나면 GitHub Pages 사이트에 새 데이터가 보일 때까지 확인한다.
- 다 끝나고 화면을 닫으면 서버도 알아서 꺼진다.

바탕 화면 바로 가기: pythonw.exe update-now.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROGRESS = ROOT / "progress.json"
LOCAL_STATUS = ROOT / "site" / "data" / "status.json"
SITE_URL = os.environ.get("PE_SITE_URL", "https://hhhwss12.github.io/pe-atlas/")
TASK = "PE Atlas"
PORT = 18765
RUN_LIMIT_MS = 9 * 60 * 1000  # 예약 작업의 실행 시간 한도
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

lock = threading.Lock()
state = {"phase": "starting", "attached": False, "error": "", "progress": None,
         "deploy": {"state": "wait", "note": ""}, "opened": int(time.time() * 1000)}
last_poll = [time.time()]


def ms() -> int:
    return int(time.time() * 1000)


def read_progress() -> dict | None:
    try:
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def running(p: dict | None) -> bool:
    return bool(p) and not p.get("done") and ms() - p.get("started", 0) < RUN_LIMIT_MS


def set_state(**kw) -> None:
    with lock:
        state.update(kw)


def live_fetched_at() -> int | None:
    req = urllib.request.Request(f"{SITE_URL}data/status.json?t={ms()}", headers={"User-Agent": "PEAtlas-updater"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8")).get("fetchedAt")
    except Exception:
        return None


def watch_deploy(p: dict) -> None:
    pages = next((s for s in p["steps"] if s["key"] == "pages"), {})
    if pages.get("note"):  # 바뀐 것이 없어 올리지 않음
        set_state(deploy={"state": "skip", "note": "올린 것이 없어 건너뜀"})
        return
    try:
        want = json.loads(LOCAL_STATUS.read_text(encoding="utf-8")).get("fetchedAt")
    except (OSError, ValueError):
        want = None
    t0 = ms()
    set_state(deploy={"state": "run", "note": "GitHub Pages 가 새 파일을 내보내는 중", "t0": t0})
    while ms() - t0 < 8 * 60 * 1000:
        got = live_fetched_at()
        if got and want and got >= want:
            set_state(deploy={"state": "ok", "note": "사이트에서 새 데이터 확인", "t0": t0, "t1": ms()})
            return
        time.sleep(8)
    set_state(deploy={"state": "fail", "note": "8분 안에 확인하지 못했습니다. 잠시 뒤 사이트를 새로고침해 보세요.", "t0": t0, "t1": ms()})


def worker() -> None:
    p = read_progress()
    if running(p):
        set_state(attached=True)
        mine = p.get("started", 0)
    else:
        mine = ms() - 2000
        try:
            (ROOT / ".force-run").write_text("1", encoding="utf-8")  # 다른 PC 가 1분 안에 한 게 아니면 바로 수집
        except OSError:
            pass
        r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            out = (r.stderr or r.stdout).decode("cp949", errors="replace").strip()
            set_state(phase="done", error=f"예약 작업 '{TASK}' 을 실행하지 못했습니다. install-task.ps1 을 먼저 실행해 주세요.\n{out}")
            return
    # 이번 실행의 progress.json 이 나타날 때까지 기다린다.
    t = asked = time.time()
    while True:
        p = read_progress()
        if p and p.get("started", 0) >= mine:
            break
        if time.time() - t > 60:
            set_state(phase="done", error="1분이 지나도 수집이 시작되지 않았습니다. publish.log 를 확인해 주세요.")
            return
        if time.time() - asked > 8:  # 앞 회차가 저장소를 정리하는 중이면 Windows 가 실행 요청을 무시한다
            asked = time.time()
            subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, creationflags=NO_WINDOW)
        time.sleep(0.5)
    set_state(phase="running")
    while True:
        p = read_progress() or p
        set_state(progress=p)
        if p.get("done") or ms() - p.get("started", 0) > RUN_LIMIT_MS + 30_000:
            break
        time.sleep(0.7)
    pages_ok = any(s["key"] == "pages" and s["state"] == "ok" for s in p.get("steps", []))
    if p.get("done") and p.get("ok") and pages_ok:
        watch_deploy(p)
    elif p.get("done") and p.get("ok"):
        set_state(deploy={"state": "skip", "note": ""})
    elif not p.get("done"):
        set_state(error="수집이 제한 시간 안에 끝나지 않았습니다. publish.log 를 확인해 주세요.")
    else:
        set_state(deploy={"state": "skip", "note": ""})
    set_state(phase="done", finished=ms())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 콘솔이 없으니 조용히
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            self._send(200, PAGE.replace("__SITE__", SITE_URL).encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/icon.png":
            self._send(200, (ROOT / "static" / "icon-192.png").read_bytes(), "image/png")
        elif path == "/style.css":
            self._send(200, (ROOT / "static" / "style.css").read_bytes(), "text/css; charset=utf-8")
        elif path == "/state":
            last_poll[0] = time.time()
            with lock:
                body = json.dumps({**state, "now": ms()}, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")


APP_BROWSERS = [
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]


def open_window(url: str) -> None:
    """주소창·탭 없는 앱 창으로 연다(Edge/Chrome 앱 모드). 없으면 기본 브라우저."""
    profile = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "PEAtlasUpdater"
    for exe in APP_BROWSERS:
        if exe.is_file():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--window-size=540,800", "--window-position=120,60",
                                  f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                                  "--disable-features=Translate"], creationflags=NO_WINDOW)
                return
            except OSError:
                continue
    webbrowser.open(url)


def main() -> int:
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        open_window(url)  # 이미 진행 화면이 떠 있으면 그 화면을 다시 연다
        return 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=worker, daemon=True).start()
    open_window(url)
    started = time.time()
    while True:
        time.sleep(2)
        with lock:
            done = state["phase"] == "done" and state["deploy"]["state"] not in ("run",)
        idle = time.time() - last_poll[0]
        # 끝났고 화면이 닫혔으면(10초 동안 조회 없음) 또는 끝나고 10분이 지나면 종료. 최대 30분.
        if (done and idle > 10) or (done and time.time() - state.get("finished", ms()) / 1000 > 600) \
                or time.time() - started > 1800:
            break
    server.shutdown()
    return 0


PAGE = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>지금 업데이트 · PE Atlas</title>
<link rel="icon" type="image/png" sizes="192x192" href="/icon.png">
<link rel="stylesheet" href="/style.css">
<style>
  .up-wrap { max-width: 760px; }
  .up-bar { height: 10px; border-radius: 99px; background: rgba(140,150,255,.12); overflow: hidden; margin: 18px 0 6px; }
  .up-bar i { display: block; height: 100%; width: 0; border-radius: inherit; background: linear-gradient(90deg, var(--accent), var(--accent-2)); transition: width .5s ease; box-shadow: 0 0 18px rgba(79,209,255,.45); }
  .up-bar.fail i { background: var(--red); box-shadow: none; }
  .up-meta { display: flex; justify-content: space-between; font-size: 13px; color: var(--text-2); }
  .steps { list-style: none; margin: 0; padding: 0; }
  .st { display: grid; grid-template-columns: 30px minmax(0,1fr) auto; align-items: center; gap: 12px; padding: 12px 4px; border-bottom: 1px solid rgba(140,150,255,.08); }
  .st:last-child { border-bottom: 0; }
  .st-ic { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; font-size: 13px; font-weight: 800; border: 1.5px solid var(--line-2); color: var(--muted); }
  .st-name { font-weight: 600; }
  .st-note { font-size: 12.5px; color: var(--muted); margin-top: 1px; }
  .st-time { font: 600 12.5px var(--mono); color: var(--muted); }
  .st.wait .st-name { color: var(--muted); }
  .st.run { background: rgba(139,123,255,.08); border-radius: 10px; }
  .st.run .st-ic { border-color: transparent; border-top-color: var(--accent-2); border-right-color: var(--accent); border-width: 2.5px; animation: spin .8s linear infinite; }
  .st.run .st-time { color: var(--accent-2); }
  .st.ok .st-ic { background: rgba(52,211,153,.15); border-color: rgba(52,211,153,.5); color: var(--green); }
  .st.skip .st-ic { color: var(--muted); border-style: dashed; }
  .st.skip .st-name { color: var(--text-2); }
  .st.fail .st-ic { background: rgba(248,113,113,.15); border-color: rgba(248,113,113,.5); color: var(--red); }
  .st.fail .st-note { color: var(--red); }
  .up-result { margin-top: 16px; display: none; }
  .up-result.show { display: block; }
  .up-result.ok { border-color: rgba(52,211,153,.35); }
  .up-result.bad { border-color: rgba(248,113,113,.4); }
  .up-result h2 { margin: 0 0 6px; font-size: 18px; }
  .up-result pre { white-space: pre-wrap; font: 12.5px/1.5 var(--mono); color: var(--text-2); margin: 8px 0 0; }
  .up-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
  .up-actions a { text-decoration: none; }
  .btn-primary { background: linear-gradient(90deg, rgba(139,123,255,.5), rgba(79,209,255,.35)); border-color: rgba(139,123,255,.7); }
  @keyframes spin { to { transform: rotate(360deg); } }
  /* 작은 앱 창에 맞춤 */
  html, body { min-height: 100%; }
  .topbar-inner { height: 52px; }
  .brand-name { display: inline !important; }
  .up-wrap { padding: 18px 18px 24px !important; }
  .hero h1 { font-size: 28px; margin: 4px 0; }
  .hero-kicker { font-size: 11px; }
  .up-wrap .card { padding: 14px 16px; }
  .st { padding: 9px 4px; }
  .footer-note { text-align: center; font-size: 12px; color: var(--muted); margin-top: 14px; }
</style></head>
<body>
<header class="topbar"><div class="topbar-inner">
  <a href="__SITE__" class="brand" aria-label="사이트 열기">
    <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 32 32" width="22" height="22"><circle cx="16" cy="16" r="8" fill="#fff" fill-opacity=".95"/><ellipse cx="16" cy="16" rx="14" ry="5" fill="none" stroke="#fff" stroke-width="2" stroke-opacity=".75" transform="rotate(-22 16 16)"/></svg></span>
    <span class="brand-name">PE <b>Atlas</b></span>
  </a>
  <span class="tag tag-purple" style="margin-left:auto">🔄 지금 업데이트</span>
</div></header>
<main class="container up-wrap">
  <section class="hero">
    <div class="hero-kicker">PE Atlas Update</div>
    <h1 id="title">업데이트 준비 중</h1>
    <p id="sub">수집 작업을 시작하고 있습니다.</p>
    <div class="up-bar" id="bar"><i></i></div>
    <div class="up-meta"><span id="count">0 / 10 단계</span><span id="elapsed">0초</span></div>
  </section>
  <section class="card" style="margin-top:18px">
    <div class="card-head"><h2 class="card-title">진행 과정</h2><span class="pill" id="pill">대기</span></div>
    <ol class="steps" id="steps"></ol>
  </section>
  <section class="card up-result" id="result"></section>
  <div class="footer-note">이 창을 닫아도 업데이트는 계속됩니다.</div>
</main>
<script>
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const dur = (a, b) => { if (!a) return ''; const s = Math.max(0, Math.round(((b || Date.now()) - a) / 1000)); return s < 60 ? s + '초' : Math.floor(s / 60) + '분 ' + (s % 60) + '초'; };
const ICON = { wait: '', run: '', ok: '✓', skip: '–', fail: '✕' };
const LABEL = { wait: '대기', run: '진행 중', ok: '완료', skip: '건너뜀', fail: '실패' };
const DEPLOY = { key: 'deploy', label: '사이트에 반영 확인' };
let stopped = false, failures = 0;

function render(s) {
  const p = s.progress;
  const steps = (p ? p.steps : []).slice();
  steps.push({ ...DEPLOY, ...s.deploy });
  if (!p) for (const x of ['코드 업데이트 확인','마을 데이터 받기','국가 데이터 받기','주민 데이터 받기','접속자 목록 받기','사이트 파일 만들기','거래소·전략 물자 추적','누적 기록 올리기','사이트 올리기'].reverse()) steps.unshift({ label: x, state: 'wait' });
  $('#steps').innerHTML = steps.map((x) => `<li class="st ${x.state}">
      <span class="st-ic" aria-hidden="true">${ICON[x.state] || ''}</span>
      <div><div class="st-name">${esc(x.label)}</div>${x.note ? `<div class="st-note">${esc(x.note)}</div>` : ''}</div>
      <span class="st-time">${x.state === 'run' ? dur(x.t0) : x.state === 'ok' || x.state === 'fail' ? dur(x.t0, x.t1) : x.state === 'skip' ? '건너뜀' : ''}</span></li>`).join('');
  const finished = steps.filter((x) => ['ok', 'skip', 'fail'].includes(x.state)).length;
  const runningNow = steps.some((x) => x.state === 'run') ? 0.5 : 0;
  $('#bar i').style.width = Math.round(((finished + runningNow) / steps.length) * 100) + '%';
  $('#count').textContent = `${finished} / ${steps.length} 단계`;
  const t0 = p ? p.started : s.opened;
  const tEnd = s.phase === 'done' ? (s.deploy.t1 || s.finished || (p && p.finished)) : null;
  $('#elapsed').textContent = '걸린 시간 ' + dur(t0, tEnd);
  const cur = steps.find((x) => x.state === 'run');
  const bad = s.error || (p && p.done && !p.ok) || s.deploy.state === 'fail';
  $('#bar').classList.toggle('fail', !!(s.error || (p && p.done && !p.ok)));
  if (s.phase === 'done') {
    $('#title').textContent = bad ? (s.deploy.state === 'fail' && p && p.ok ? '올리기는 끝났어요' : '업데이트 실패') : '업데이트 완료';
    $('#sub').textContent = bad ? '아래 내용을 확인해 주세요.' : '사이트에 새 데이터가 올라갔습니다.';
    $('#pill').textContent = bad ? '확인 필요' : '완료';
    const msg = s.error || (p && p.error) || (s.deploy.state === 'fail' ? s.deploy.note : '');
    const r = $('#result');
    r.className = 'card up-result show ' + (bad ? 'bad' : 'ok');
    r.innerHTML = `<h2>${bad ? '⚠️ 확인이 필요합니다' : '✅ 모두 끝났습니다'}</h2>
      <div class="muted">${bad ? '' : '사이트를 새로고침하면 새 데이터가 보입니다. 이 탭은 닫아도 됩니다.'}</div>
      ${msg ? `<pre>${esc(msg)}</pre>` : ''}
      <div class="up-actions"><a class="btn btn-primary" href="__SITE__" target="_blank" rel="noopener">사이트 열기</a><button class="btn" type="button" onclick="window.close()">닫기</button></div>`;
    document.title = (bad ? '⚠️ ' : '✅ ') + '업데이트 · PE Atlas';
  } else {
    $('#title').textContent = s.attached ? '진행 중인 업데이트' : '업데이트 중';
    $('#sub').textContent = s.attached ? '이미 자동 수집이 돌고 있어서, 그 진행을 보여드립니다.' : (cur ? cur.label + '…' : '수집 작업을 시작하고 있습니다.');
    if (s.attached && cur) $('#sub').textContent += ' 지금: ' + cur.label;
    $('#pill').textContent = cur ? '진행 중' : '대기';
    document.title = '⏳ 업데이트 중 · PE Atlas';
  }
}

async function tick() {
  if (stopped) return;
  try {
    const s = await (await fetch('/state', { cache: 'no-store' })).json();
    failures = 0;
    render(s);
    if (s.phase === 'done' && s.deploy.state !== 'run') { stopped = true; return; }
  } catch (e) {
    if (++failures > 5) { $('#sub').textContent = '진행 화면 서버와 연결이 끊겼습니다. 바로 가기를 다시 눌러 주세요.'; return; }
  }
  setTimeout(tick, 900);
}
tick();
</script>
</body></html>
"""

if __name__ == "__main__":
    sys.exit(main())
