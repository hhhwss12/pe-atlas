"""
마을·국가 규모 추이(주민 수, 금고, 클레임, 마을 수).

한 시간에 한 번(정각이 지난 첫 수집) data/trends.jsonl 에 한 줄을 남긴다. 이름이 바뀌어도 이어지도록
고유 ID(uuid 앞 12자리, renames.sid)를 키로 쓴다. 파일이 너무 커지지 않게 7일이 지난 기록은
6시간에 하나, 60일이 지난 기록은 하루에 하나만 남기고 400일이 지나면 버린다.

한 줄: {"t": ms, "n": {ID: [주민, 국고, 클레임, 마을 수]}, "tw": {ID: [주민, 금고, 클레임]}}
값을 모르는 칸은 null 이다(2026-12-27 이전 기록은 옛 사이트 빌드에서 되살린 것이라 일부 국고가 비어 있다).
여러 PC 가 함께 쓰는 파일이라 datasync.py 가 충돌 때 시각 기준으로 합친다.
"""
from __future__ import annotations

import json

import core
import renames
from core import num

HOUR = 3_600_000
DAY = 24 * HOUR
KST = 9 * HOUR  # 시간 칸을 한국 시간 정각에 맞춘다
FILE = core.DATA / "trends.jsonl"
KEEP_MS = 400 * DAY
FINE_MS = 7 * DAY  # 이보다 최근 기록은 한 시간 간격 그대로
MID_MS = 60 * DAY  # 이보다 최근이면 6시간 간격, 더 오래되면 하루 간격


def _bucket(t: int, now: int) -> tuple[str, int]:
    age = now - t
    if age <= FINE_MS:
        return "h", (t + KST) // HOUR
    if age <= MID_MS:
        return "q", (t + KST) // (6 * HOUR)
    return "d", (t + KST) // DAY


def parse(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # 충돌 표시 같은 깨진 줄
        if isinstance(row, dict) and isinstance(row.get("t"), (int, float)):
            rows.append(row)
    rows.sort(key=lambda r: r["t"])
    return rows


def load() -> list[dict]:
    try:
        return parse(FILE.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def thin(rows: list[dict], now: int) -> list[dict]:
    """시각순 rows 에서 칸마다 첫 줄만 남긴다."""
    out, seen = [], set()
    for r in rows:
        if now - r["t"] > KEEP_MS:
            continue
        b = _bucket(r["t"], now)
        if b not in seen:
            seen.add(b)
            out.append(r)
    return out


def sample(s: core.Snapshot) -> dict:
    n, tw = {}, {}
    for key, nat in s.nations.items():
        i = renames.sid(nat.get("uuid"))
        if i:
            st = s.nation_stats.get(key) or {}
            n[i] = [int(nat.get("memberCount") or 0), round(num(nat.get("balance"))),
                    int(st.get("claims") or 0), int(st.get("towns") or 0)]
    for town in s.towns.values():
        i = renames.sid(town.get("uuid"))
        if i:
            tw[i] = [int(town.get("memberCount") or 0), round(num(town.get("balance"))), int(town.get("claimSize") or 0)]
    return {"t": s.fetched_at, "n": n, "tw": tw}


def _write(rows: list[dict]) -> None:
    tmp = FILE.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(FILE)


def record(s: core.Snapshot) -> list[dict]:
    """이번 시간 칸의 기록이 없으면 한 줄 남긴다. 정리된 전체 기록(시각순)을 돌려준다."""
    rows = load()
    now = s.fetched_at
    last = rows[-1]["t"] if rows else 0
    added = now > last and (now + KST) // HOUR != (last + KST) // HOUR
    if added:
        rows.append(sample(s))
    kept = thin(rows, now)
    if added or len(kept) != len(rows):
        _write(kept)
    return kept


def series(rows: list[dict]) -> tuple[dict[str, list], dict[str, list]]:
    """(국가, 마을) 별 [[t, 값...], ...]. 키는 renames.sid."""
    n: dict[str, list] = {}
    tw: dict[str, list] = {}
    for r in rows:
        t = r["t"]
        for i, v in (r.get("n") or {}).items():
            n.setdefault(i, []).append([t, *v])
        for i, v in (r.get("tw") or {}).items():
            tw.setdefault(i, []).append([t, *v])
    return n, tw


def change(points: list, now: int, period: int = 7 * DAY) -> dict | None:
    """period 전(기록이 그보다 짧으면 가장 오래된 기록)과 지금 값의 차이. 하루치 기록도 없으면 None.
    그때 값을 모르는 지표는 하루 반 안에서 다음으로 아는 값을 쓰고, 그래도 없으면 그 지표만 None."""
    if len(points) < 2:
        return None
    base = next((p for p in points if p[0] >= now - period), points[0])
    cur = points[-1]
    if cur[0] - base[0] < DAY - HOUR:
        return None
    d = []
    for i in range(1, len(cur)):
        b = next((p for p in points if p[0] >= base[0] and p[i] is not None), None)
        known = b and cur[i] is not None and b[0] - base[0] <= 1.5 * DAY and cur[0] - b[0] >= DAY - HOUR
        d.append(cur[i] - b[i] if known else None)
    return {"since": base[0], "d": d}
