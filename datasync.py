"""
누적 기록(data/)을 GitHub 의 main 과 맞춘다.

여러 PC 가 같은 파일 끝에 줄을 덧붙이므로 git 이 자동으로 합치지 못하고 충돌할 수 있다. 충돌하면
GitHub 쪽을 기준으로 삼고, 이 PC 에만 있는 기록을 시각으로 골라 덧붙인다. git 이 병합 도중 상태로
멈춰 있어도(rebase-merge 가 남은 경우) 스스로 빠져나온다.

버리기 전의 커밋은 refs/backup/pre-sync 에, 커밋하지 않은 코드 수정은 refs/backup/dirty 에 남긴다.
"""
from __future__ import annotations

import bisect
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MAIN = "refs/remotes/origin/main"
SAME_MS = 5 * 60 * 1000  # 이 시간 안의 두 기록은 두 PC 가 같은 때 수집한 같은 내용으로 본다
CODE_ONLY = ("--", ".", ":(exclude)data")


def _rows(text: str) -> list[dict]:
    """JSONL 을 읽는다. 충돌 표시(<<<<<<< 등)처럼 깨진 줄은 버린다."""
    out = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and "t" in row:
            out.append(row)
    return out


def union(remote_rows, local_rows):
    """GitHub 쪽 줄에, 이 PC 에만 있는 시각의 줄을 더해 시각순으로 돌려준다."""
    remote_rows = sorted(remote_rows, key=lambda r: r["t"])
    times = [r["t"] for r in remote_rows]

    def near(t):
        i = bisect.bisect_left(times, t)
        return any(abs(times[j] - t) <= SAME_MS for j in (i - 1, i) if 0 <= j < len(times))

    seen: set[int] = set()
    extra = [r for r in local_rows if not near(r["t"]) and not (r["t"] in seen or seen.add(r["t"]))]
    return sorted(remote_rows + extra, key=lambda r: r["t"])


def merge(remote_hist, remote_events, local_hist, local_events):
    """(차트, 활동, 이 PC 가 더 최근인지) 를 돌려준다."""
    last = max((r["t"] for r in remote_hist), default=0)
    # 차트는 GitHub 에 빈 시간대도 채운다. 활동은 GitHub 마지막 수집 뒤의 것만 붙인다
    # (그 전의 빈 시간대는 상대 PC 가 다음 비교에서 이미 잡았으므로 붙이면 두 번 나온다).
    hist = union(remote_hist, local_hist)
    events = remote_events + [e for e in local_events if e["t"] > last + SAME_MS]
    newer = any(r["t"] > last + SAME_MS for r in local_hist)
    return hist, events, newer


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _write_rows(path: Path, rows: list[dict]) -> None:
    text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")


def _git_path(git, name: str) -> Path:
    return ROOT / git("rev-parse", "--git-path", name).stdout.strip()


def stuck(git) -> bool:
    return (any(_git_path(git, n).exists() for n in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD"))
            or git("symbolic-ref", "--quiet", "HEAD", check=False).stdout.strip() != "refs/heads/main")


def commit_data(git, message: str) -> bool:
    git("add", "data")
    if git("diff", "--cached", "--quiet", "--", "data", check=False).returncode == 0:
        return False
    git("commit", "--quiet", "-m", message, "--", "data")
    return True


def rebuild(git, log) -> None:
    """GitHub 의 main 을 기준으로 다시 맞추고 이 PC 에만 있는 기록과 코드 커밋을 얹는다. 먼저 fetch 해 둘 것."""
    local_hist, local_events = _rows(_read(DATA / "history.jsonl")), _rows(_read(DATA / "events.jsonl"))
    local_trends = _rows(_read(DATA / "trends.jsonl"))
    local_snap = _read(DATA / "snapshot.json")
    try:
        json.loads(local_snap)
    except json.JSONDecodeError:
        local_snap = git("show", "refs/heads/main:data/snapshot.json", check=False).stdout
    show = lambda name: git("show", f"{MAIN}:data/{name}").stdout
    hist, events, newer = merge(_rows(show("history.jsonl")), _rows(show("events.jsonl")), local_hist, local_events)
    # 마을·국가 추이(trends.py). 아직 GitHub 에 없을 수 있다.
    trends = union(_rows(git("show", f"{MAIN}:data/trends.jsonl", check=False).stdout), local_trends)

    old = git("rev-parse", "HEAD").stdout.strip()
    git("update-ref", "refs/backup/pre-sync", old)
    code = git("rev-list", "--reverse", "--no-merges", "HEAD", "refs/heads/main", f"^{MAIN}", *CODE_ONLY).stdout.split()
    if git("diff", "--name-only", "HEAD", *CODE_ONLY).stdout.strip():
        dirty = git("stash", "create", check=False).stdout.strip()
        if not dirty:
            raise RuntimeError("커밋하지 않은 코드 수정을 보관하지 못해 멈춥니다")
        git("update-ref", "refs/backup/dirty", dirty)
        log("커밋하지 않은 코드 수정을 refs/backup/dirty 에 보관했습니다")

    for cmd in ("rebase", "cherry-pick", "merge"):
        git(cmd, "--quit", check=False)
    git("symbolic-ref", "HEAD", "refs/heads/main")
    git("reset", "--hard", "--quiet", MAIN)
    for c in code:
        if git("cherry-pick", c, check=False).returncode != 0:
            if not git("diff", "--name-only", "HEAD").stdout.strip():
                git("cherry-pick", "--quit", check=False)  # 이미 들어 있는 커밋
                continue
            git("cherry-pick", "--abort", check=False)
            log(f"코드 커밋 {c[:9]} 은 맞지 않아 뺐습니다(refs/backup/pre-sync 에 남아 있음)")
    _write_rows(DATA / "history.jsonl", hist)
    _write_rows(DATA / "events.jsonl", events)
    if trends:
        _write_rows(DATA / "trends.jsonl", trends)
    if newer and local_snap:
        (DATA / "snapshot.json").write_text(local_snap, encoding="utf-8")
    commit_data(git, "data: 여러 PC 기록 합침")
    log(f"누적 기록을 GitHub 과 다시 맞췄습니다(차트 {len(hist)}, 활동 {len(events)}, 추이 {len(trends)})")


def pull(git, log) -> bool:
    """수집 전에 main 을 받는다. 실패하면 False(수집은 계속해도 된다)."""
    lock = _git_path(git, "index.lock")
    if lock.exists() and time.time() - lock.stat().st_mtime > 15 * 60:
        lock.unlink()  # 수집 도중 PC 가 꺼지면 남는다
        log("오래된 git 잠금 파일을 지웠습니다")
    r = git("fetch", "--quiet", "origin", "+refs/heads/main:" + MAIN, check=False)
    if r.returncode != 0:
        log(f"pull 실패: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    if not stuck(git):
        commit_data(git, "data: 올리지 못한 기록")
        if git("rebase", "--autostash", "--quiet", MAIN, check=False).returncode == 0:
            return True
        git("rebase", "--abort", check=False)  # 충돌 표시가 섞이지 않은 이 PC 의 기록으로 되돌린 뒤 합친다
    rebuild(git, log)
    return True


def push(git, log) -> None:
    """main 을 올린다. 그사이 다른 PC 가 먼저 올렸으면 합쳐서 다시 올린다."""
    err = ""
    for attempt in range(3):
        r = git("push", "--quiet", "origin", "HEAD:refs/heads/main", check=False)
        if r.returncode == 0:
            return
        err = r.stderr.strip()[:200]
        log(f"누적 기록 push 재시도 ({attempt + 1}): {err}")
        if attempt < 2 and git("fetch", "--quiet", "origin", "+refs/heads/main:" + MAIN, check=False).returncode == 0:
            if stuck(git) or git("merge-base", "--is-ancestor", MAIN, "HEAD", check=False).returncode != 0:
                rebuild(git, log)
    raise RuntimeError(f"누적 기록 push 실패: {err}")
