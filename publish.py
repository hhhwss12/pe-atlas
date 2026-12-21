#!/usr/bin/env python3
"""
PE Atlas: 내 PC 에서 수집하고 GitHub Pages 에 올린다. Windows 작업 스케줄러가 10분마다 실행한다.

PlanetEarth API 는 데이터센터 IP(GitHub Actions 등)의 요청을 막기 때문에 수집은 이 PC 에서 한다.

1. collect.py 로 한 번 수집하고 site/ 를 만든다.
2. 누적 기록(data/)을 main 브랜치에 커밋하고 올린다.
3. site/ 를 gh-pages 브랜치에 커밋하고 올린다. GitHub Pages 는 이 브랜치를 공개한다.
   저장소가 커지지 않도록 날짜가 바뀌면 gh-pages 이력을 한 커밋으로 새로 시작한다.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
LOG = ROOT / "publish.log"
PAGES_BRANCH = "gh-pages"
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
    env = dict(os.environ, GIT_INDEX_FILE=str(ROOT / ".git" / "pages-index"))
    git("--work-tree", str(SITE), "add", "-A", "--", ".", env=env)
    tree = git("--work-tree", str(SITE), "write-tree", env=env).stdout.strip()

    parent = git("rev-parse", "--verify", "--quiet", f"refs/heads/{PAGES_BRANCH}", check=False).stdout.strip()
    if parent and git("rev-parse", f"{parent}^{{tree}}").stdout.strip() == tree:
        log("사이트 변경 없음")
        return False
    today = dt.date.today().isoformat()
    parent_day = git("log", "-1", "--format=%cs", parent).stdout.strip() if parent else ""
    fresh = parent_day != today  # 하루에 한 번 이력을 새로 시작
    # gh-pages 는 만들어 낸 결과물이라 가장 최근 것이 정답이다. 여러 PC 가 번갈아 올리면 이 PC 의
    # gh-pages 가 GitHub 것보다 뒤처져 있을 수 있으므로 항상 덮어쓴다.

    args = ["commit-tree", tree, "-m", f"site: {stamp}"]
    if not fresh:
        args += ["-p", parent]
    commit = git(*args).stdout.strip()
    git("update-ref", f"refs/heads/{PAGES_BRANCH}", commit)
    push(f"+{PAGES_BRANCH}:{PAGES_BRANCH}")
    return True


def main() -> int:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
