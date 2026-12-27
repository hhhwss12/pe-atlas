#!/usr/bin/env python3
"""
한 번 수집하고 정적 사이트(site/)를 만든다. publish.py 가 10분마다 실행한다.

- data/ : 차트 기록(history.jsonl), 활동 기록(events.jsonl), 직전 스냅샷(snapshot.json).
          main 브랜치에 커밋되어 다음 실행으로 이어진다.
- site/ : gh-pages 브랜치로 올리는 결과물. index.html, static/, data/*.json
          상세 정보는 이름의 해시로 나눈 조각 파일(t/, n/, r/)에 담는다.

로컬 확인:  python collect.py  →  python -m http.server 8000 -d site
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import shutil
import sys
import time
import zlib
from pathlib import Path

import core
import progress
import renames as rn
import spend
import strategic
import trends
from core import Snapshot, log, num, split_list

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
STATIC = ROOT / "static"
# 관리자 전용. 두 파일 모두 이 PC 에만 두고 GitHub 에 올리지 않는다(.gitignore).
ALLIANCE_FILE = ROOT / "alliances.json"  # 직접 정하는 동맹체 목록
ADMIN_PASSWORD_FILE = ROOT / "admin-password.txt"  # 관리자 페이지 비밀번호
ADMIN_ITER = 200_000  # PBKDF2 반복 횟수. static/app.js 는 파일에 적힌 값을 쓴다.
ADMIN_HISTORY = ROOT / "admin-history.jsonl"  # 동맹체 현금 기록(이 PC 에만 둠)
HOUR = 3_600_000
DAY = 24 * HOUR
CHANGE_PERIODS = {"1h": HOUR, "24h": DAY, "7d": 7 * DAY, "30d": 30 * DAY}

# 조각 파일 개수. static/app.js 의 SHARDS 와 같아야 한다.
SHARDS = {"t": 64, "n": 16, "r": 1024}
INTERVAL_SEC = 600  # 워크플로 예약 주기(표시용)
RES_RANK_TOP = 1000
EVENTS_RECENT = 3000
EV_CAP = {"r": 200, "t": 300, "n": 300}
ALLIANCE_EVENT_TYPES = {
    "nation_ally", "nation_unally", "nation_enemy", "nation_unenemy",
    "nation_new", "nation_gone", "nation_leader", "town_nation", "nation_rename",
}
RESIDENT_FROM_TO = {"town_mayor", "nation_leader"}  # from/to 가 주민 이름인 활동


def shard(name: str, n: int) -> int:
    """FNV-1a 32bit. static/app.js 의 shard() 와 같은 결과를 낸다."""
    h = 0x811C9DC5
    for b in name.lower().encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h % n


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def admin_password() -> str:
    pw = os.environ.get("PE_ADMIN_PASSWORD", "")
    if not pw and ADMIN_PASSWORD_FILE.exists():
        pw = ADMIN_PASSWORD_FILE.read_text(encoding="utf-8-sig")
    return pw.strip()


def update_admin_history(alliances: list[dict], t: int, renames: dict[str, str] | None = None) -> list[dict]:
    """동맹체·국가별 현금을 기록에 더하고 전체 기록을 돌려준다.

    한 줄: {"t", "a": {동맹체: [총자산, 국고, 마을금고, 주민잔고, 접속]}, "n": {국가: [총자산, 국고, 주민잔고]}}
    최근 2일은 수집마다, 그보다 오래된 것은 1시간에 하나만 남기고 400일 넘은 것은 지운다.
    """
    rows: list[dict] = []
    if ADMIN_HISTORY.exists():
        for line in ADMIN_HISTORY.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    for r in rows:  # 이름이 바뀐 국가는 옛 기록도 새 이름으로 이어 붙인다
        n = r.get("n") or {}
        for old, new in (renames or {}).items():
            if old in n and new not in n:
                n[new] = n.pop(old)
    if not rows or rows[-1]["t"] < t:
        rows.append({
            "t": t,
            "a": {a["name"]: [round(a["assets"]), round(a["nationBank"]), round(a["townBank"]),
                              round(a["residentCash"]), a["online"]] for a in alliances},
            "n": {r["name"]: [round(r["assets"]), round(r["balance"]), round(r["residentCash"])]
                  for a in alliances for r in a["nations"]},
        })
    kept, last_hour = [], None
    for r in rows:
        age = t - r["t"]
        if age > 400 * DAY:
            continue
        if age > 2 * DAY:
            hour = r["t"] // HOUR
            if hour == last_hour:
                continue
            last_hour = hour
        kept.append(r)
    tmp = ADMIN_HISTORY.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in kept),
                   encoding="utf-8")
    tmp.replace(ADMIN_HISTORY)
    return kept


def attach_cash_changes(alliances: list[dict], hist: list[dict], now: int) -> None:
    """기간별 현금 변화와 7일 추이를 동맹체·국가에 붙인다. 비교할 기록이 없으면 None."""

    def at(period: int):
        # 기준 시각 이전의 가장 최근 기록. 기록이 짧으면 기간의 절반 이상 지난 가장 오래된 기록을 쓴다.
        target = now - period
        best = None
        for r in hist:
            if r["t"] <= target:
                best = r
            else:
                break
        if best is None and hist and now - hist[0]["t"] >= period / 2:
            best = hist[0]
        return best

    bases = {k: at(p) for k, p in CHANGE_PERIODS.items()}
    week = [r for r in hist if now - r["t"] <= 7 * DAY]
    step = max(1, len(week) // 200)  # 차트 점은 200개 안팎
    week = week[::step] + ([week[-1]] if week and week[-1] is not week[::step][-1] else [])
    for a in alliances:
        cur = [a["assets"], a["nationBank"], a["townBank"], a["residentCash"]]
        a["change"] = {}
        for k, base in bases.items():
            old = base and base["a"].get(a["name"])
            a["change"][k] = ({"since": base["t"], "d": [round(c - o) for c, o in zip(cur, old[:4])]}
                              if old else None)
        a["series"] = [[r["t"]] + r["a"][a["name"]][:4] for r in week if a["name"] in r["a"]]
        for n in a["nations"]:
            ncur = [n["assets"], n["balance"], n["residentCash"]]
            n["change"] = {}
            for k in ("24h", "7d"):
                old = bases[k] and bases[k]["n"].get(n["name"])
                n["change"][k] = [round(c - o) for c, o in zip(ncur, old)] if old else None


def encrypt_for_admin(obj, password: str) -> dict:
    """관리자 데이터를 비밀번호로 암호화한다. 사이트는 공개 정적 호스팅이라 이 방법으로만 숨길 수 있다.

    PBKDF2-HMAC-SHA256 으로 키 64바이트(암호화 32 + 검증 32)를 만들고,
    HMAC-SHA256(키, nonce || 블록번호) 를 키 흐름으로 XOR 한 뒤 HMAC 으로 변조와 비밀번호를 검증한다.
    표준 라이브러리만으로 만들 수 있고 브라우저 WebCrypto 로 풀 수 있다. static/app.js 의 adminDecrypt() 와 짝이다.
    """
    plain = zlib.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    salt, nonce = os.urandom(16), os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ADMIN_ITER, 64)
    enc_key, mac_key = key[:32], key[32:]
    stream = bytearray()
    for i in range((len(plain) + 31) // 32):
        stream += hmac.new(enc_key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
    ct = bytes(a ^ b for a, b in zip(plain, stream))
    mac = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {"v": 1, "iter": ADMIN_ITER, "salt": b64(salt), "nonce": b64(nonce), "ct": b64(ct), "mac": b64(mac)}


def index_events(events: list[dict]):
    """활동 기록을 주민/마을/국가별로 최신순 묶음으로 나눈다."""
    by_r: dict[str, list] = {}
    by_t: dict[str, list] = {}
    by_n: dict[str, list] = {}

    def add(d, key, e, cap):
        lst = d.setdefault(key, [])
        if len(lst) < cap:
            lst.append(e)

    for e in reversed(events):
        names = {e["r"]} if e.get("r") else set()
        if e["type"] in RESIDENT_FROM_TO:
            names.update(x for x in (e.get("from"), e.get("to")) if x)
        for nm in names:
            add(by_r, nm, e, EV_CAP["r"])
        for tw in e.get("tw", ()):
            add(by_t, tw, e, EV_CAP["t"])
        for na in e.get("na", ()):
            add(by_n, na, e, EV_CAP["n"])
    return by_r, by_t, by_n


def town_detail(s: Snapshot, t: dict, events: list, trend: list | None = None) -> dict:
    key = t["name"].lower()
    members = s.town_members.get(key, [])
    nation = s.nations.get((t.get("nation") or "").lower())
    return {
        "town": t,
        "row": s.town_row(t),
        "members": [s.res_brief(r) for r in members],
        "memberCash": sum(num(r.get("balance")) for r in members),
        "assets": s.town_assets.get(key, 0),
        "balanceRank": s.town_rank.get(key),
        "totalTowns": len(s.towns),
        "nation": s.nation_row(nation) if nation else None,
        # 트러스트 목록은 UUID 로 오는 경우가 있어 이름으로 바꾼다.
        "trusted": [s.uuid_to_name.get(x, x) for x in split_list(t.get("trustedResidents"))],
        "outlaws": [s.uuid_to_name.get(x, x) for x in split_list(t.get("outlaws"))],
        "events": events,
        "trend": trend or [],  # [[t, 주민, 금고, 클레임], ...]
    }


def nation_detail(s: Snapshot, n: dict, events: list, trend: list | None = None) -> dict:
    key = n["name"].lower()
    towns = sorted(s.nation_towns.get(key, []), key=lambda t: -int(t.get("memberCount") or 0))
    members = [r for t in towns for r in s.town_members.get(t["name"].lower(), [])]
    members.sort(key=lambda r: -num(r.get("balance")))
    return {
        "nation": n,
        "row": s.nation_row(n),
        "towns": [s.town_row(t) for t in towns],
        "topResidents": [s.res_brief(r) for r in members[:15]],
        "onlineMembers": [s.res_brief(r) for r in members if r["name"].lower() in s.online_set],
        "residentCash": sum(num(r.get("balance")) for r in members),
        "balanceRank": s.nation_rank.get(key),
        "totalNations": len(s.nations),
        "allies": split_list(n.get("allies")),
        "enemies": split_list(n.get("enemies")),
        "events": events,
        "trend": trend or [],  # [[t, 주민, 국고, 클레임, 마을 수], ...]
    }


def detect_ally_groups(s: Snapshot) -> list[list[str]]:
    """게임 안에서 서로 동맹인 국가끼리 이어 묶은 무리. 동맹체를 정할 때 참고용으로 보여준다."""
    allies = {k: {a.lower() for a in split_list(n.get("allies")) if a.lower() in s.nations and a.lower() != k}
              for k, n in s.nations.items()}
    mutual = {k: {a for a in v if k in allies[a]} for k, v in allies.items()}
    seen: set[str] = set()
    groups: list[list[str]] = []
    for start in sorted(mutual):
        if start in seen or not mutual[start]:
            continue
        group, stack = set(), [start]
        while stack:
            x = stack.pop()
            if x not in group:
                group.add(x)
                stack.extend(mutual[x] - group)
        seen |= group
        rows = sorted((s.nations[k] for k in group), key=lambda n: (-int(n.get("memberCount") or 0), n["name"]))
        groups.append([n["name"] for n in rows])
    groups.sort(key=lambda g: (-len(g), g[0]))
    return groups


ID_KEY = "_국가ID"  # alliances.json 안에 수집기가 자동으로 적는 국가 고유 ID → 이름 (손대지 않아도 됨)


def _norm_nation(x: str) -> str:
    """손으로 적은 이름도 맞춰 준다: 대소문자, 공백↔밑줄, 끝의 마침표("U.S.A." → U.S.A) 차이는 무시한다."""
    return "_".join(x.replace("_", " ").split()).rstrip(".").lower()


def follow_nation_renames(s: Snapshot) -> dict[str, str]:
    """국가 이름이 바뀌어도 고유 ID(uuid)로 알아보고 alliances.json 의 이름을 새 이름으로 고친다.

    수집할 때마다 모든 국가의 ID → 이름을 alliances.json 에 적어 두고, 다음 수집 때 같은 ID 의 이름이
    달라졌으면 바뀐 것으로 본다. 돌려주는 값: {옛 이름: 새 이름} (서버 표기, 밑줄 포함)
    """
    try:
        cfg = json.loads(ALLIANCE_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(cfg, dict):
        return {}
    cur = {n["uuid"]: n["name"] for n in s.nations.values() if n.get("uuid") and n.get("name")}
    if not cur:  # 서버가 ID 를 안 주면 아무것도 바꾸지 않는다
        return {}
    known = cfg.get(ID_KEY) if isinstance(cfg.get(ID_KEY), dict) else {}
    renames = {known[u]: name for u, name in cur.items() if known.get(u) and known[u] != name}
    by_old = {_norm_nation(o): n for o, n in renames.items()}
    changed = False
    for a in cfg.get("alliances") or []:
        if not isinstance(a, dict):
            continue
        for key in ("nations", "alliesOf"):
            names = a.get(key)
            if isinstance(names, str):
                names = [names]
            if not isinstance(names, list):
                continue
            new = [by_old.get(_norm_nation(str(x)), x) for x in names]
            if new != names:
                a[key], changed = new, True
    for old, new in renames.items():
        log(f"국가 이름 바뀜: {old} → {new} (동맹체 목록과 기록을 새 이름으로 이어 갑니다)")
    if changed or known != cur:
        cfg[ID_KEY] = dict(sorted(cur.items(), key=lambda kv: kv[1].lower()))
        tmp = ALLIANCE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, ALLIANCE_FILE)
    return renames


def load_alliance_config() -> list[dict]:
    """alliances.json(직접 정하는 동맹체 목록)을 읽는다. 잘못된 항목은 건너뛴다."""
    try:
        cfg = json.loads(ALLIANCE_FILE.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        log(f"alliances.json 을 읽지 못했습니다: {e}")
        return []
    out, seen = [], set()
    for a in cfg.get("alliances", []) if isinstance(cfg, dict) else []:
        if not isinstance(a, dict):
            continue
        name = str(a.get("name") or "").strip()
        nations = [str(x).strip() for x in a.get("nations") or [] if str(x).strip()]
        # "alliesOf": 이 국가들과 그 게임 안 동맹국을 수집할 때마다 자동으로 넣는다.
        allies_of = a.get("alliesOf") or []
        allies_of = [str(x).strip() for x in ([allies_of] if isinstance(allies_of, str) else allies_of) if str(x).strip()]
        if not name or not (nations or allies_of) or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "nations": nations, "alliesOf": allies_of, "note": str(a.get("note") or "").strip(),
                    "watch": bool(a.get("watch"))})
    return out


def build_alliances(s: Snapshot) -> tuple[list[dict], dict[str, list[str]]]:
    """alliances.json 에 적은 국가들을 묶어 동맹체별 합계를 낸다.

    돌려주는 값: (동맹체 목록, 국가 소문자 이름 → 속한 동맹체 이름들)
    """
    out: list[dict] = []
    of: dict[str, list[str]] = {}
    norm = _norm_nation

    by_norm = {norm(n["name"]): k for k, n in s.nations.items()}
    for cfg in load_alliance_config():
        keys, missing = [], []
        names = list(cfg["nations"])
        for nm in cfg["alliesOf"]:
            k = s.nations.get(nm.lower()) and nm.lower() or by_norm.get(norm(nm))
            names.append(nm)
            if k:
                names.extend(split_list(s.nations[k].get("allies")))
        for nm in names:
            k = s.nations.get(nm.lower()) and nm.lower() or by_norm.get(norm(nm))
            if k:
                if k not in keys:
                    keys.append(k)
            else:
                missing.append(nm)
        rows = sorted((s.nation_row(s.nations[k]) for k in keys), key=lambda r: (-r["assets"], r["name"]))
        towns = [t for k in keys for t in s.nation_towns.get(k, [])]
        residents = [r for t in towns for r in s.town_members.get(t["name"].lower(), [])]
        residents.sort(key=lambda r: -num(r.get("balance")))
        online = [r for r in residents if r["name"].lower() in s.online_set]
        names = {r["name"] for r in rows}
        allies = sorted({x for k in keys for x in split_list(s.nations[k].get("allies"))
                         if x.lower() in s.nations and x not in names})
        enemies = sorted({x for k in keys for x in split_list(s.nations[k].get("enemies"))
                          if x.lower() in s.nations and x not in names})
        for r in rows:
            r["online"] = sum(1 for p in online if (p.get("nation") or "") == r["name"])
            r["residentCash"] = sum(num(p.get("balance")) for p in residents if (p.get("nation") or "") == r["name"])
        out.append({
            "name": cfg["name"],
            "note": cfg["note"],
            "watch": cfg["watch"],  # 돈 쓰임새를 추적하는 감시 대상
            "nations": rows,
            "missing": missing,  # 서버에 없는 국가 이름(오타나 해체)
            "count": len(rows),
            "members": sum(r["members"] for r in rows),
            "towns": len(towns),
            "claims": sum(r["claims"] for r in rows),
            "nationBank": sum(r["balance"] for r in rows),
            "townBank": sum(num(t.get("balance")) for t in towns),
            "residentCash": sum(num(r.get("balance")) for r in residents),
            "assets": sum(r["assets"] for r in rows),
            "online": len(online),
            "onlineMembers": [s.res_brief(r) for r in online],
            "topResidents": [s.res_brief(r) for r in residents[:15]],
            "outsideAllies": allies,
            "enemies": enemies,
        })
        for k in keys:
            of.setdefault(k, []).append(cfg["name"])
    return out, of


def resident_detail(s: Snapshot, r: dict, events: list) -> dict:
    town = s.towns.get((r.get("town") or "").lower())
    return {
        "resident": r,
        "brief": s.res_brief(r),
        "balanceRank": s.res_rank.get(r["name"].lower()),
        "totalResidents": len(s.residents),
        "town": s.town_row(town) if town else None,
        "friends": split_list(r.get("friends")),
        "events": events,
    }


def online_stats(history: list[dict], now: int) -> dict:
    """최근 4주 접속자 수를 요일(월=0)·시각(한국 시간)별로 평균 내고, 최근 24시간/7일 최고 접속을 찾는다."""
    kst = dt.timezone(dt.timedelta(hours=9))
    sums = [[0.0] * 24 for _ in range(7)]
    cnt = [[0] * 24 for _ in range(7)]
    first, peak24, peak7 = None, None, None
    for h in history:
        t, v = h.get("t") or 0, h.get("online")
        if v is None or t < now - 28 * DAY:
            continue
        first = t if first is None else min(first, t)
        d = dt.datetime.fromtimestamp(t / 1000, kst)
        sums[d.weekday()][d.hour] += v
        cnt[d.weekday()][d.hour] += 1
        if t >= now - 7 * DAY and (peak7 is None or v > peak7[1]):
            peak7 = [t, v]
        if t >= now - DAY and (peak24 is None or v > peak24[1]):
            peak24 = [t, v]
    avg = [[round(sums[w][h] / cnt[w][h], 1) if cnt[w][h] else None for h in range(24)] for w in range(7)]
    return {"heat": {"since": first, "avg": avg}, "peak24h": peak24, "peak7d": peak7}


def with_now(points: list | None, cur: list) -> list:
    """추이 기록 끝에 이번 수집 값을 붙인다(한 시간에 한 번만 기록하므로)."""
    pts = list(points or [])
    if not pts or pts[-1][0] != cur[0]:
        pts.append(cur)
    return pts


def online_payload(s: Snapshot, history: list[dict] | None = None) -> dict:
    players = []
    for name in s.online:
        r = s.residents.get(name.lower())
        players.append(s.res_brief(r) if r else {"name": name, "town": "", "nation": "", "online": True})
    by_nation: dict[str, int] = {}
    for p in players:
        k = p.get("nation") or ""
        by_nation[k] = by_nation.get(k, 0) + 1
    return {
        "total": len(players),
        "players": players,
        "byNation": sorted(([k, v] for k, v in by_nation.items()), key=lambda kv: -kv[1]),
        "fetchedAt": s.fetched_at,
        **online_stats(history or [], s.fetched_at),
    }


def build_site(store: core.Store) -> None:
    s = store.snap
    progress.step("build")
    if SITE.exists():
        shutil.rmtree(SITE)
    shutil.copytree(STATIC, SITE / "static")
    # 디자인을 바꾸면 브라우저가 예전 CSS/JS 를 쓰지 않도록 내용 해시를 붙인다.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js"):
        h = hashlib.md5((STATIC / name).read_bytes()).hexdigest()[:8]
        html = html.replace(f"static/{name}\"", f"static/{name}?v={h}\"")
    (SITE / "index.html").write_text(html, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    d = SITE / "data"

    write(d / "status.json", {
        "ready": True,
        "fetchedAt": s.fetched_at,
        "interval": INTERVAL_SEC,
        "historyPoints": len(store.history),
        "events": len(store.events),
    })
    write(d / "summary.json", s.summary)
    for rng in core.RANGES:
        write(d / f"history-{rng}.json", {"range": rng, "points": store.history_points(rng)})
    write(d / "events.json", {"events": list(reversed(store.events[-EVENTS_RECENT:]))})
    write(d / "rank-residents.json", {"items": [s.res_brief(r) for r in s.res_by_balance[:RES_RANK_TOP]]})

    # 마을·국가 규모 추이. 실패해도 사이트는 만든다.
    trend_rows: list[dict] = []
    try:
        trend_rows = trends.record(s)
    except Exception as e:
        log(f"추이 기록 실패: {e!r}")
    n_series, t_series = trends.series(trend_rows)
    since = trend_rows[0]["t"] if trend_rows else s.fetched_at
    t_trend: dict[str, list] = {}
    for key, t in s.towns.items():
        cur = [s.fetched_at, int(t.get("memberCount") or 0), round(num(t.get("balance"))), int(t.get("claimSize") or 0)]
        t_trend[key] = with_now(t_series.get(rn.sid(t.get("uuid"))), cur)
    n_trend: dict[str, list] = {}
    for key, n in s.nations.items():
        st = s.nation_stats[key]
        cur = [s.fetched_at, int(n.get("memberCount") or 0), round(num(n.get("balance"))), st["claims"], st["towns"]]
        n_trend[key] = with_now(n_series.get(rn.sid(n.get("uuid"))), cur)

    write(d / "towns.json", {"trendSince": since, "rows": [
        {**s.town_row(t), "chg": trends.change(t_trend[k], s.fetched_at)} for k, t in s.towns.items()]})
    write(d / "nations.json", {"trendSince": since, "rows": [
        {**s.nation_row(n), "chg": trends.change(n_trend[k], s.fetched_at),
         "allies": split_list(n.get("allies")), "enemies": split_list(n.get("enemies"))}
        for k, n in s.nations.items()]})
    write(d / "online.json", online_payload(s, store.history))
    by_r, by_t, by_n = index_events(store.events)

    # 관리자 페이지: 동맹체 현황. 비밀번호가 없으면 만들지 않는다.
    password = admin_password()
    if password:
        ren = getattr(store, "renames", None) or rn.empty()
        try:
            nat = {**ren["n"], **follow_nation_renames(s)}
        except Exception as e:  # 실패해도 예전처럼 이름으로 찾는다
            nat = dict(ren["n"])
            log(f"국가 이름 변경 확인 실패: {e!r}")
        ren = {"r": ren["r"], "t": ren["t"], "n": nat}
        alliances, _ = build_alliances(s)
        for a in alliances:
            # 동맹체 국가들의 외교·지도부 변화만 모은다.
            seen_ev, evs = set(), []
            for r in a["nations"]:
                for e in by_n.get(r["name"], []):
                    if e["type"] in ALLIANCE_EVENT_TYPES and id(e) not in seen_ev:
                        seen_ev.add(id(e))
                        evs.append(e)
            evs.sort(key=lambda e: -e["t"])
            a["events"] = evs[:100]
        attach_cash_changes(alliances, update_admin_history(alliances, s.fetched_at, nat), s.fetched_at)
        strategic_view = None
        try:
            progress.step("auction")
            spend_rows, trade_rows = spend.track(s, alliances, s.fetched_at, ren)
            for a in alliances:
                if a["watch"]:
                    a["spend"] = spend.summarize(spend_rows, a, s, s.fetched_at)
            state = spend._load_state() or {}
            nation_alliance = {r["name"]: a["name"] for a in alliances for r in a["nations"]}
            strategic_view = strategic.summarize(trade_rows, state.get("list") or {}, s, nation_alliance,
                                                 state.get("start"), s.fetched_at)
        except Exception as e:  # 추적이 실패해도 사이트는 만든다
            log(f"돈 쓰임새·전략 물자 추적 실패: {e!r}")
        admin = {"rows": alliances, "detected": detect_ally_groups(s), "fetchedAt": s.fetched_at,
                 "strategic": strategic_view}
        write(d / "admin.json", encrypt_for_admin(admin, password))

    write(d / "search.json", {
        "r": [[r["name"], r.get("town") or "", r.get("nation") or ""] for r in s.residents.values()],
        "t": [[t["name"], t.get("nation") or "", int(t.get("memberCount") or 0)] for t in s.towns.values()],
        "n": [[n["name"], int(n.get("memberCount") or 0), s.nation_stats[k]["towns"]] for k, n in s.nations.items()],
    })

    groups = {
        "t": (s.towns, lambda o: town_detail(s, o, by_t.get(o["name"], []), t_trend.get(o["name"].lower()))),
        "n": (s.nations, lambda o: nation_detail(s, o, by_n.get(o["name"], []), n_trend.get(o["name"].lower()))),
        "r": (s.residents, lambda o: resident_detail(s, o, by_r.get(o["name"], []))),
    }
    for kind, (mapping, build) in groups.items():
        count = SHARDS[kind]
        shards: list[dict] = [{} for _ in range(count)]
        for key, obj in mapping.items():
            shards[shard(key, count)][key] = build(obj)
        for i, part in enumerate(shards):
            write(d / kind / f"{i}.json", part)


def main() -> int:
    store = core.Store()
    for attempt in range(3):
        retry = store.refresh()
        if store.snap is not None:
            break
        if attempt < 2:
            wait = min(90, int(retry or 30) + 1)
            log(f"{wait}초 뒤 다시 시도합니다")
            progress.note("resident" if "resident" in (store.last_error or "") else "town", f"{store.last_error[:80]} · {wait}초 뒤 다시 시도")
            time.sleep(wait)
    if store.snap is None:
        log("수집에 실패해 사이트를 만들지 않았습니다:", store.last_error)
        return 1
    started = time.time()
    build_site(store)
    size = sum(f.stat().st_size for f in SITE.rglob("*") if f.is_file())
    log(f"사이트 생성 완료: {size / 1e6:.1f}MB, {time.time() - started:.1f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
