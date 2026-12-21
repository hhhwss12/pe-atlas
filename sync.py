"""
여러 PC 가 번갈아 수집할 수 있게 관리자 전용 파일을 맞춘다.

- 동맹체 목록·추적 기록(PRIVATE_FILES)은 GitHub 에 그대로 올리면 안 되므로 관리자 비밀번호로 암호화해
  `private` 브랜치에 한 커밋으로 올린다(매번 덮어써서 저장소가 커지지 않음). 비밀번호가 없으면 풀 수 없다.
- 수집 전에 그 브랜치를 받아, 다른 PC 가 더 최근에 올렸으면 이 PC 의 파일을 그것으로 바꾼다.
- 다른 PC 가 방금 수집했으면 이번 회차는 건너뛴다(두 PC 가 동시에 수집해 기록이 엉키지 않게).

커밋 메시지: "private: <PC ID> <밀리초 시각>". 저장소가 공개라 PC 이름 대신 이름의 해시를 쓰고,
진짜 이름은 암호화한 내용 안에만 둔다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import socket
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANCH = "private"
PRIVATE_FILES = ["alliances.json", "admin-history.jsonl", "admin-spend.jsonl", "admin-spend-state.json",
                 "admin-trades.jsonl"]
STAMP_FILE = ROOT / ".private-stamp"  # 이 PC 가 마지막으로 맞춘(받거나 올린) 시각
FORCE_FILE = ROOT / ".force-run"  # update-now.py 가 만든다: 지금 업데이트 버튼
# 다른 PC 가 이 시간 안에 올렸으면 자동 수집은 건너뜀. 수집 간격(10분)보다 길어야 두 PC 가 같은 분에
# 동시에 수집하지 않고, 수집하던 PC 가 계속 맡다가 멈췄을 때만 넘어간다.
BUSY_MS = 15 * 60 * 1000
BUSY_FORCE_MS = 60_000  # 버튼으로 실행하면 1분만 기다림


def machine() -> str:
    return (os.environ.get("PE_MACHINE") or socket.gethostname() or "pc").replace(" ", "_")


def machine_id() -> str:
    return hashlib.sha256(machine().encode("utf-8")).hexdigest()[:10]


def _ms() -> int:
    return int(time.time() * 1000)


def _keys(password: str, salt: bytes, it: int):
    k = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, it, 64)
    return k[:32], k[32:]


def _stream(enc_key: bytes, nonce: bytes, n: int) -> bytes:
    out = bytearray()
    for i in range((n + 31) // 32):
        out += hmac.new(enc_key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
    return bytes(out[:n])


def _xor(a: bytes, b: bytes) -> bytes:
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(len(a), "big")


def encrypt(obj, password: str, it: int = 200_000) -> dict:
    plain = zlib.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    salt, nonce = os.urandom(16), os.urandom(16)
    enc_key, mac_key = _keys(password, salt, it)
    ct = _xor(plain, _stream(enc_key, nonce, len(plain)))
    mac = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {"v": 1, "iter": it, "salt": b64(salt), "nonce": b64(nonce), "ct": b64(ct), "mac": b64(mac)}


def decrypt(box: dict, password: str):
    d = lambda k: base64.b64decode(box[k])
    salt, nonce, ct, mac = d("salt"), d("nonce"), d("ct"), d("mac")
    enc_key, mac_key = _keys(password, salt, int(box.get("iter", 200_000)))
    if not hmac.compare_digest(hmac.new(mac_key, nonce + ct, hashlib.sha256).digest(), mac):
        raise ValueError("비밀번호가 다르거나 파일이 손상되었습니다")
    return json.loads(zlib.decompress(_xor(ct, _stream(enc_key, nonce, len(ct)))).decode("utf-8"))


def _local_stamp() -> int:
    try:
        return int(STAMP_FILE.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def _set_stamp(ms: int) -> None:
    STAMP_FILE.write_text(str(ms), encoding="utf-8")


class Unreachable(Exception):
    """공유 브랜치를 받지 못함(인터넷·GitHub 문제). 이때 올리면 다른 PC 의 기록을 덮어쓸 수 있다."""


def remote_info(git) -> tuple[str, int, str] | None:
    """private 브랜치를 받아 (올린 PC, 올린 시각, 커밋) 를 돌려준다. 브랜치가 아직 없으면 None.
    받지 못하면 Unreachable."""
    r = git("fetch", "--quiet", "origin", f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}", check=False)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if "couldn't find remote ref" in err.lower():
            return None
        raise Unreachable(err.splitlines()[-1] if err else "git fetch 실패")
    r = git("log", "-1", "--format=%H %s", f"refs/remotes/origin/{BRANCH}", check=False)
    parts = r.stdout.strip().split()
    if r.returncode != 0 or len(parts) < 4 or parts[1] != "private:":
        return None
    try:
        return parts[2], int(parts[3]), parts[0]
    except ValueError:
        return None


def busy_elsewhere(info) -> tuple[str, int] | None:
    """다른 PC 가 방금 수집했으면 (그 PC, 몇 초 전) 을 돌려준다."""
    forced = FORCE_FILE.exists()
    if forced:
        try:
            FORCE_FILE.unlink()
        except OSError:
            pass
    if not info or info[0] == machine_id():
        return None
    age = _ms() - info[1]
    if 0 <= age < (BUSY_FORCE_MS if forced else BUSY_MS):
        return info[0], age // 1000
    return None


def remote_name(git, info, password: str) -> str:
    """암호화한 내용 안의 PC 이름. 못 풀면 ID."""
    try:
        return decrypt(json.loads(git("show", f"{info[2]}:private.json", check=False).stdout), password).get("machine") or info[0]
    except Exception:
        return info[0]


def restore(git, info, password: str, log) -> bool:
    """다른 PC 가 더 최근에 올린 관리자 파일이 있으면 받아서 이 PC 의 파일을 바꾼다."""
    if not info or not password or info[0] == machine_id() or info[1] <= _local_stamp():
        return False
    # 더 최근 기록을 받지 못하면 예외를 낸다: 호출한 쪽은 이번 회차에 올리지 않아야 한다(덮어쓰기 방지).
    r = git("show", f"{info[2]}:private.json")
    files = decrypt(json.loads(r.stdout), password)["files"]
    for name in PRIVATE_FILES:
        if name in files:
            tmp = ROOT / (name + ".sync.tmp")
            tmp.write_text(files[name], encoding="utf-8")
            os.replace(tmp, ROOT / name)
    _set_stamp(info[1])
    log(f"다른 PC({decrypt(json.loads(r.stdout), password).get('machine', info[0])})가 올린 관리자 파일을 받았습니다")
    return True


def upload(git, password: str, info, log) -> None:
    """이 PC 의 관리자 파일을 암호화해 private 브랜치에 한 커밋으로 덮어쓴다.
    수집하는 사이에 다른 PC 가 먼저 올렸으면(info 이후 바뀜) 덮어쓰지 않는다."""
    if not password:
        return
    files = {}
    for name in PRIVATE_FILES:
        p = ROOT / name
        if p.exists():
            files[name] = p.read_text(encoding="utf-8-sig")
    if not files:
        return
    now = _ms()
    box = encrypt({"files": files, "machine": machine(), "t": now}, password)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(box, f)
        tmp = f.name
    try:
        blob = git("hash-object", "-w", tmp).stdout.strip()
    finally:
        os.unlink(tmp)
    # -z: 줄바꿈 대신 NUL 로 끝낸다(Windows 텍스트 모드가 \n 을 \r\n 으로 바꿔 파일 이름에 \r 이 붙는 것 방지)
    tree = git("mktree", "-z", input_text=f"100644 blob {blob}\tprivate.json\0").stdout.strip()
    commit = git("commit-tree", tree, "-m", f"private: {machine_id()} {now}").stdout.strip()
    lease = f"--force-with-lease=refs/heads/{BRANCH}:{info[2] if info else ''}"
    r = git("push", "--quiet", lease, "origin", f"{commit}:refs/heads/{BRANCH}", check=False)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if "stale info" in err or "rejected" in err:
            log("다른 PC 가 방금 관리자 파일을 올려서 이번 것은 올리지 않았습니다(다음 회차에 그것을 받음)")
            return
        raise RuntimeError(err[:200] or "push 실패")
    _set_stamp(now)


def _check() -> int:
    """설치 확인: 비밀번호로 private 브랜치를 풀 수 있는지 보고, 더 최근이면 받는다."""
    import sys

    sys.path.insert(0, str(ROOT))
    from collect import admin_password
    from publish import git, log

    pw = admin_password()
    if not pw:
        print("admin-password.txt 가 없습니다.")
        return 1
    info = remote_info(git)
    if not info:
        print("GitHub 에 아직 공유된 관리자 파일이 없습니다. 원래 PC 가 한 번 수집하면 생깁니다.")
        return 0
    r = git("show", f"{info[2]}:private.json")
    try:
        files = decrypt(json.loads(r.stdout), pw)["files"]
    except ValueError as e:
        print(f"풀지 못했습니다: {e}")
        return 2
    age = (_ms() - info[1]) // 60000
    print(f"공유된 관리자 파일 확인: {remote_name(git, info, pw)} 가 {age}분 전에 올림, 파일 {len(files)}개")
    restore(git, info, pw, log)
    return 0


if __name__ == "__main__":
    raise SystemExit(_check())
