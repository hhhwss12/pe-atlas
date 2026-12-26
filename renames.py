"""
주민·마을·국가의 이름이 바뀌어도 같은 대상으로 이어 간다.

서버는 셋 모두에 바뀌지 않는 고유 ID(uuid)를 준다. 직전 스냅샷(data/snapshot.json)의 각 항목 끝에
ID 앞 12자리를 적어 두고, 이번 수집에서 같은 ID 의 이름이 달라졌으면 이름이 바뀐 것으로 본다.

이름이 바뀌면:
- 직전 스냅샷의 이름을 새 이름으로 고쳐서 "탈퇴·해체·새로 생김" 같은 엉뚱한 활동이 나오지 않게 하고
- 지난 활동 기록·관리자 기록의 옛 이름도 새 이름으로 바꿔 한 사람/마을/국가의 기록이 이어지게 하며
- "이름 변경" 활동을 하나 남긴다.
"""
from __future__ import annotations

KINDS = ("r", "t", "n")  # 주민, 마을, 국가
# 스냅샷 항목에서 ID 를 둔 자리
ID_AT = {"r": 6, "t": 2, "n": 3}
EVENT_TYPE = {"r": "resident_rename", "t": "town_rename", "n": "nation_rename"}
# 활동의 from/to 가 무엇의 이름인지
FROM_TO_KIND = {
    "town_mayor": "r", "nation_leader": "r",
    "town_join": "t", "town_leave": "t", "town_move": "t",
    "nation_join": "n", "nation_leave": "n", "nation_move": "n", "town_nation": "n",
}


def sid(uuid) -> str:
    return str(uuid or "").replace("-", "")[:12]


def empty() -> dict[str, dict[str, str]]:
    return {k: {} for k in KINDS}


def any_renamed(ren) -> bool:
    return bool(ren) and any(ren.get(k) for k in KINDS)


def detect(prev: dict, cur: dict) -> dict[str, dict[str, str]]:
    """{종류: {옛 이름: 새 이름}}. 예전 스냅샷처럼 ID 가 없으면 빈 결과."""
    out = empty()
    for k in KINDS:
        i = ID_AT[k]
        old = {v[i]: name for name, v in (prev.get(k) or {}).items() if len(v) > i and v[i]}
        for name, v in (cur.get(k) or {}).items():
            if len(v) > i and v[i] and old.get(v[i]) not in (None, name):
                out[k][old[v[i]]] = name
    return out


def _list(s: str, m: dict) -> str:
    return ",".join(sorted(m.get(x.strip(), x.strip()) for x in s.split(",") if x.strip())) if s else s


def apply_snapshot(snap: dict, ren) -> None:
    """직전 스냅샷의 이름과 이름을 가리키는 칸(소속 마을·국가, 시장, 지도자, 동맹)을 새 이름으로 바꾼다."""
    r, t, n = ren["r"], ren["t"], ren["n"]
    snap["r"] = {r.get(k, k): [t.get(v[0], v[0]), n.get(v[1], v[1]), *v[2:]] for k, v in snap.get("r", {}).items()}
    snap["t"] = {t.get(k, k): [r.get(v[0], v[0]), n.get(v[1], v[1]), *v[2:]] for k, v in snap.get("t", {}).items()}
    snap["n"] = {n.get(k, k): [r.get(v[0], v[0]), *[_list(x, n) for x in v[1:3]], *v[3:]]
                 for k, v in snap.get("n", {}).items()}


def events(ren, t: int) -> list[dict]:
    out = []
    for k in KINDS:
        for old, new in sorted(ren[k].items()):
            e = {"t": t, "type": EVENT_TYPE[k], "from": old, "to": new}
            e[{"r": "r", "t": "tw", "n": "na"}[k]] = new if k == "r" else [new]
            out.append(e)
    return out


def apply_event(e: dict, ren) -> bool:
    """지난 활동 하나의 옛 이름을 새 이름으로 바꾼다. 바꿨으면 True."""
    if e.get("type") in EVENT_TYPE.values():
        return False  # 이름 변경 기록 자체는 옛 이름을 남겨 둔다
    before = repr(e)
    if e.get("r"):
        e["r"] = ren["r"].get(e["r"], e["r"])
    for key, k in (("tw", "t"), ("na", "n")):
        if isinstance(e.get(key), list):
            e[key] = [ren[k].get(x, x) for x in e[key]]
    k = FROM_TO_KIND.get(e.get("type"))
    if k:
        for key in ("from", "to"):
            if isinstance(e.get(key), str):
                e[key] = ren[k].get(e[key], e[key])
    return repr(e) != before


# 관리자 기록(감시 지출, 전략 물자 거래)의 칸 → 종류. 거래의 seller/buyer 는 {"name", "nation"} 사전이다.
ADMIN_FIELDS = {"r": "r", "to": "r", "seller": "r", "buyer": "r", "buyerCandidates": "r",
                "n": "n", "toN": "n", "nation": "n", "town": "t"}
PERSON_FIELDS = {"name": "r", "nation": "n"}


def apply_admin(row, ren):
    """관리자 기록 한 줄의 이름을 바꾼 새 값을 돌려준다(물건 정보 같은 다른 칸은 건드리지 않음)."""
    def fix(v, k):
        if isinstance(v, str):
            return ren[k].get(v, v)
        if isinstance(v, list):
            return [fix(x, k) for x in v]
        if isinstance(v, dict):
            return {key: fix(x, PERSON_FIELDS[key]) if key in PERSON_FIELDS else x for key, x in v.items()}
        return v

    if not isinstance(row, dict):
        return row
    return {key: fix(v, ADMIN_FIELDS[key]) if key in ADMIN_FIELDS else v for key, v in row.items()}
