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

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import core
from core import Snapshot, log, num, split_list

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
STATIC = ROOT / "static"

# 조각 파일 개수. static/app.js 의 SHARDS 와 같아야 한다.
SHARDS = {"t": 64, "n": 16, "r": 1024}
INTERVAL_SEC = 600  # 워크플로 예약 주기(표시용)
RES_RANK_TOP = 1000
EVENTS_RECENT = 3000
EV_CAP = {"r": 200, "t": 300, "n": 300}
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


def town_detail(s: Snapshot, t: dict, events: list) -> dict:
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
    }


def nation_detail(s: Snapshot, n: dict, events: list) -> dict:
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
    }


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


def online_payload(s: Snapshot) -> dict:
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
    }


def build_site(store: core.Store) -> None:
    s = store.snap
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
    write(d / "towns.json", {"rows": [s.town_row(t) for t in s.towns.values()]})
    write(d / "nations.json", {"rows": [s.nation_row(n) for n in s.nations.values()]})
    write(d / "online.json", online_payload(s))
    write(d / "search.json", {
        "r": [[r["name"], r.get("town") or "", r.get("nation") or ""] for r in s.residents.values()],
        "t": [[t["name"], t.get("nation") or "", int(t.get("memberCount") or 0)] for t in s.towns.values()],
        "n": [[n["name"], int(n.get("memberCount") or 0), s.nation_stats[k]["towns"]] for k, n in s.nations.items()],
    })

    by_r, by_t, by_n = index_events(store.events)
    groups = {
        "t": (s.towns, lambda o: town_detail(s, o, by_t.get(o["name"], []))),
        "n": (s.nations, lambda o: nation_detail(s, o, by_n.get(o["name"], []))),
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
