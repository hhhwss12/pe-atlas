#!/usr/bin/env python3
"""
PE Atlas: 내 PC 에서 수집하고 GitHub Pages 에 올린다. Windows 작업 스케줄러가 10분마다 실행한다.

PlanetEarth API 는 데이터센터 IP(GitHub Actions 등)의 요청을 막기 때문에 수집은 이 PC 에서 한다.

1. collect.py 로 한 번 수집하고 site/ 를 만든다.
2. 누적 기록(data/)을 main 브랜치에 커밋하고 올린다.
3. site/ 를 gh-pages 브랜치에 커밋하고 올린다. GitHub Pages 는 이 브랜치를 공개한다.
   gh-pages 는 만들어 낸 결과물이라 최신 것만 있으면 되므로 매번 부모 없는 커밋 하나로 덮어쓴다.
4. 하루에 한 번 지난 사이트 파일 같은 쓰지 않는 git 객체를 지운다(.git 이 끝없이 커지지 않게).
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
LOG = ROOT / "publish.log"
PAGES_BRANCH = "gh-pages"
PAGES_REFS = (f"refs/heads/{PAGES_BRANCH}", f"refs/remotes/origin/{PAGES_BRANCH}")
PRIVATE_REF = "refs/remotes/origin/private"  # 관리자 파일을 통째로 암호화해 매번 덮어쓰는 브랜치
PAGES_INDEX = ROOT / ".git" / "pages-index"  # site/ 전용 인덱스
TIDY_STAMP = ROOT / ".git" / "pe-tidy-day"  # 마지막으로 저장소를 정리한 날
RUN_LOCK = ROOT / ".git" / "pe-run.lock"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # 예약 실행 때 콘솔 창이 뜨지 않게


def log(msg: str) -> None:
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    if LOG.exists() and LOG.stat().st_size > 1_000_000:
        LOG.replace(LOG.with_suffix(".log.old"))
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def git(*args: str, env: dict | None = None, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess:
    r = subprocess.run(
        ["git", *args], cwd=ROOT, env=env, capture_output=True, text=True, input=input_text,
        encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
    )
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패: {(r.stderr or r.stdout).strip()}")
    return r


def push(refspec: str) -> None:
    for attempt in range(3):
        r = git("push", "--quiet", "origin", refspec, check=False)
        if r.returncode == 0:
            return
        log(f"push 재시도 ({attempt + 1}): {r.stderr.strip()[:200]}")
    raise RuntimeError(f"push 실패: {refspec}")


def save_history(stamp: str) -> None:
    import datasync
    import progress

    if not datasync.commit_data(git, f"data: {stamp}"):
        progress.note("history", "바뀐 것 없음")
    datasync.push(git, log)


def publish_site(stamp: str) -> bool:
    # main 의 작업 폴더/인덱스와 섞이지 않게 site/ 전용 인덱스로 트리를 만든다.
    env = dict(os.environ, GIT_INDEX_FILE=str(PAGES_INDEX))
    git("--work-tree", str(SITE), "add", "-A", "--", ".", env=env)
    tree = git("--work-tree", str(SITE), "write-tree", env=env).stdout.strip()

    parent = git("rev-parse", "--verify", "--quiet", f"refs/heads/{PAGES_BRANCH}", check=False).stdout.strip()
    if parent and git("rev-parse", f"{parent}^{{tree}}").stdout.strip() == tree:
        log("사이트 변경 없음")
        return False
    # gh-pages 는 만들어 낸 결과물이라 가장 최근 것이 정답이다. 이력을 이어 붙이면 지난 사이트 파일이
    # 하루 수백 MB 씩 쌓이므로 매번 부모 없는 커밋 하나로 만든다. 여러 PC 가 번갈아 올리면 이 PC 의
    # gh-pages 가 GitHub 것보다 뒤처져 있을 수 있으므로 항상 덮어쓴다.
    commit = git("commit-tree", tree, "-m", f"site: {stamp}").stdout.strip()
    git("update-ref", PAGES_REFS[0], commit)
    push(f"+{PAGES_BRANCH}:{PAGES_BRANCH}")
    # reflog 가 지난 커밋을 붙잡고 있으면 정리해도 지워지지 않는다.
    git("reflog", "expire", "--expire=now", "--expire-unreachable=now", *PAGES_REFS, check=False)
    return True


def only_one():
    """이 폴더에서 publish.py 가 이미 돌고 있으면 None. 파일 잠금이라 프로세스가 끝나면 저절로 풀린다."""
    f = open(RUN_LOCK, "ab")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def repo_mb() -> float:
    return sum(f.stat().st_size for f in (ROOT / ".git" / "objects").rglob("*") if f.is_file()) / 1e6


def tidy_repo() -> None:
    """하루에 한 번 쓰지 않는 git 객체(지난 사이트 파일, 이틀 지난 관리자 백업)를 지운다.
    실패해도 수집에는 영향이 없고, 다음 날 다시 한다. only_one() 으로 잠근 상태에서만 부를 것:
    다른 수집이 막 만든 객체까지 지울 수 있다."""
    today = dt.date.today().isoformat()
    try:
        if TIDY_STAMP.read_text(encoding="utf-8").strip() == today:
            return
    except OSError:
        pass
    try:
        TIDY_STAMP.write_text(today, encoding="utf-8")  # 먼저 적어서 실패해도 10분마다 다시 하지 않게
        before, started = repo_mb(), time.time()
        git("reflog", "expire", "--expire=now", "--expire-unreachable=now", *PAGES_REFS, check=False)
        # 관리자 파일은 잘못됐을 때 되돌릴 수 있게 이틀 치를 남긴다.
        git("reflog", "expire", "--expire=2.days.ago", "--expire-unreachable=2.days.ago", PRIVATE_REF, check=False)
        # 이 인덱스에만 있던 객체는 지워지므로 다음에 새로 만들게 한다(안 그러면 올리기가 계속 실패할 수 있다).
        PAGES_INDEX.unlink(missing_ok=True)
        # 기간을 두고 지우면(--prune=1.hour.ago) 아무것도 안 지워진다: 수집할 때마다 묶음 파일의 시각이
        # 새로 바뀌어서 그 안의 옛 객체가 모두 방금 만든 것으로 보인다. 예약 작업은 9분이면 끊긴다.
        r = subprocess.run(["git", "gc", "--quiet", "--prune=now"], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300, creationflags=NO_WINDOW)
        took = time.time() - started
        if r.returncode == 0:
            log(f"저장소 정리 완료 ({took:.0f}초, {before:,.0f}MB → {repo_mb():,.0f}MB)")
        else:
            log(f"저장소 정리 실패 ({took:.0f}초): {(r.stderr or r.stdout).strip()[:200]}")
    except Exception as e:
        log(f"저장소 정리 실패: {e}")


def main() -> int:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    lock = only_one()  # 끝날 때까지 쥐고 있는다
    if lock is None:
        log("이미 수집이 돌고 있어 이번 실행은 건너뜁니다")
        return 0
    import progress

    progress.start()
    progress.step("pull")
    # 다른 곳에서 올린 코드 수정을 먼저 받는다. 실패해도 수집은 계속한다.
    import datasync

    try:
        pulled = datasync.pull(git, log)
    except Exception as e:
        pulled = False
        log(f"pull 실패: {e}")
    if not pulled:
        progress.note("pull", "실패했지만 계속합니다")
    import collect
    import sync

    # 여러 PC 가 번갈아 수집: 다른 PC 가 방금 수집했으면 건너뛰고, 더 최근 관리자 파일이 있으면 받는다.
    share_ok = True  # False 면 이번 회차에 관리자 파일을 올리지 않는다(다른 PC 기록 덮어쓰기 방지)
    try:
        info = sync.remote_info(git)
    except sync.Unreachable as e:
        info, share_ok = None, False
        log(f"공유 브랜치를 받지 못해 이번에는 관리자 파일을 올리지 않습니다: {e}")
    busy = sync.busy_elsewhere(info)
    if busy:
        msg = f"다른 PC({sync.remote_name(git, info, collect.admin_password())})가 {busy[1] // 60}분 {busy[1] % 60}초 전에 업데이트해서 이번에는 건너뛰었습니다. 사이트는 이미 최신입니다."
        log(msg)
        progress.finish(True, msg)
        tidy_repo()
        return 0
    try:
        sync.restore(git, info, collect.admin_password(), log)
    except Exception as e:
        share_ok = False
        log(f"관리자 파일 받기 실패(이번에는 올리지 않음): {e}")

    try:
        code = collect.main()
    except Exception as e:
        progress.finish(False, f"수집 중 오류: {e}")
        raise
    if code != 0:
        log("수집 실패, 이번 회차는 올리지 않습니다")
        progress.finish(False, "수집에 실패해 이번 회차는 올리지 않았습니다.")
        return 1
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    try:
        progress.step("history")
        try:
            save_history(stamp)
        except Exception as e:  # 누적 기록을 못 올려도 사이트는 올린다. 다음 회차에 합쳐서 다시 올린다.
            log(f"누적 기록 올리기 실패(다음 회차에 다시 시도): {e}")
            progress.note("history", "못 올림, 다음 회차에 다시 시도")
        progress.step("pages")
        if not publish_site(stamp):
            progress.note("pages", "바뀐 것이 없어 올리지 않음")
        try:
            if share_ok:
                sync.upload(git, collect.admin_password(), info, log)
        except Exception as e:
            log(f"관리자 파일 올리기 실패(다음 회차에 다시 시도): {e}")
    except Exception as e:
        log(f"올리기 실패: {e}")
        progress.finish(False, f"올리기 실패: {e}")
        return 1
    log("올리기 완료")
    progress.finish(True)
    tidy_repo()
    return 0


if __name__ == "__main__":
    sys.exit(main())
