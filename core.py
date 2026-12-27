"""
PE Atlas 수집 코어.

- PlanetEarth API의 bulk 데이터(마을/국가/주민)와 접속자 목록을 받아 인덱스를 만듭니다.
- 직전 스냅샷과 비교해 활동 기록(마을 가입·탈퇴, 칭호 변경, 시장 변경 등)을 만듭니다.
- 서버 경제 지표를 수집할 때마다 history.jsonl 에 쌓아 차트에 씁니다.

collect.py 가 이 모듈로 한 번 수집한 뒤 정적 사이트용 JSON 을 만듭니다.
외부 패키지 없이 Python 3.9+ 표준 라이브러리만 씁니다.
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

import progress
import renames
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("PE_DATA_DIR") or (ROOT / "data"))
UPSTREAM = "https://api.planetearth.kr"
NICKNAME = os.environ.get("PE_NICKNAME", "JD_Hasung")
USER_AGENT = f"PEAtlas/1.0 (Minecraft:{NICKNAME})"
INTERVAL = 300  # 연속 실행 모드(run_forever)에서만 쓰는 주기(초)

DAY_MS = 86_400_000
EVENTS_KEEP = 100_000
HISTORY_KEEP_MS = 400 * DAY_MS
RANGES = {"24h": 1, "7d": 7, "30d": 30, "1y": 365}
CHART_POINTS = 500


# Windows 콘솔(cp949)에서 이모지 등이 섞인 로그로 죽지 않도록
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(*args):
    print(time.strftime("[%Y-%m-%d %H:%M:%S]"), *args, flush=True)


def now_ms() -> int:
    return int(time.time() * 1000)


def num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def split_list(s) -> list[str]:
    if not s:
        return []
    return [x.strip() for x in str(s).split(",") if x.strip()]


def dedupe(rows: list) -> tuple[list, int]:
    """업스트림이 같은 마을·국가를 두 번 주는 일이 있다(같은 uuid 인데 한쪽 잔고만 0 등).
    하나만 남기고(잔고가 큰 쪽) 몇 개를 뺐는지 돌려준다. 그대로 두면 개수·합계가 부풀고
    뒤에 온 잔고 0 짜리가 남아 국고가 0 으로 보인다."""
    best: dict[str, dict] = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        key = str(r.get("uuid") or "") or (r.get("name") or "").lower()
        if not key:
            continue
        cur = best.get(key)
        if cur is None or num(r.get("balance")) > num(cur.get("balance")):
            best[key] = r
    return list(best.values()), len(rows) - len(best)


def fix_towns(towns: list, residents: list, prev: dict | None) -> int:
    """주민의 소속 마을이 마을 목록에 없는 이름이면 마을의 주민 명단을 보고 바로잡는다. 고친 수를 돌려준다.
    업스트림이 악센트를 구분하지 않아 'Brasília' 주민에게 해체된 마을 'Brasilia' 가 적혀 오는 일이 있다.
    직전 스냅샷에도 같은 잘못이 적혀 있으면(그때도 없던 마을) 함께 고쳐서 '마을 이동' 활동이 잘못 생기지
    않게 한다. 그때는 있던 마을이면 진짜로 옮겼거나 이름이 바뀐 것이므로 그대로 두고 비교에 맡긴다."""
    known = {t["name"].lower() for t in towns if t.get("name")}
    lost = {r["name"]: r for r in residents if r.get("name") and r.get("town") and r["town"].lower() not in known}
    before = (prev or {}).get("r") or {}
    prev_towns = {k.lower() for k in (prev or {}).get("t") or {}}
    fixed = 0
    for t in towns if lost else ():
        for name in split_list(t.get("residents")):
            r = lost.get(name)
            if r is None or not t.get("name"):
                continue
            old = before.get(name)
            if old and old[0] == r["town"] and old[0].lower() not in prev_towns:
                old[0] = t["name"]
            r["town"] = t["name"]
            fixed += 1
    return fixed


def upstream_get(path: str, etag: str | None = None, timeout: int = 90):
    """업스트림 GET. (status, payload, etag, retry_after) 를 돌려준다. status 0 은 네트워크 오류."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(UPSTREAM + path, headers=headers)

    def decode(body: bytes, hdrs):
        if (hdrs.get("Content-Encoding") or "").lower() == "gzip":
            body = gzip.decompress(body)
        return json.loads(body.decode("utf-8"))

    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, decode(r.read(), r.headers), r.headers.get("ETag"), None
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, None, etag, None
        payload = None
        try:
            payload = decode(e.read(), e.headers)
        except Exception:
            pass
        return e.code, payload, None, e.headers.get("Retry-After")
    except Exception as e:  # 연결 실패, 타임아웃 등
        return 0, {"error": {"message": str(e)}}, None, None


def upstream_error_message(payload) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            return err.get("message") or err.get("code") or "upstream error"
        if err:
            return str(err)
    return "upstream error"


# --------------------------------------------------------------------------- 인덱스


class Snapshot:
    """한 번의 수집 결과로 만든 읽기 전용 인덱스."""

    def __init__(self, towns: list, nations: list, residents: list, online: list[str], fetched_at: int):
        self.fetched_at = fetched_at
        self.towns = {t["name"].lower(): t for t in towns if t.get("name")}
        self.nations = {n["name"].lower(): n for n in nations if n.get("name")}
        self.residents = {r["name"].lower(): r for r in residents if r.get("name")}
        self.uuid_to_name = {r["uuid"]: r["name"] for r in residents if r.get("uuid") and r.get("name")}
        self.online = sorted(online, key=str.lower)
        self.online_set = {n.lower() for n in online}

        self.town_members: dict[str, list] = {}
        for r in residents:
            t = (r.get("town") or "").lower()
            if t:
                self.town_members.setdefault(t, []).append(r)
        for lst in self.town_members.values():
            lst.sort(key=lambda r: -num(r.get("balance")))

        self.nation_towns: dict[str, list] = {}
        for t in towns:
            n = (t.get("nation") or "").lower()
            if n:
                self.nation_towns.setdefault(n, []).append(t)

        self.town_assets: dict[str, float] = {}
        for key, t in self.towns.items():
            self.town_assets[key] = num(t.get("balance")) + sum(num(r.get("balance")) for r in self.town_members.get(key, []))

        self.nation_stats: dict[str, dict] = {}
        for key, n in self.nations.items():
            ts = self.nation_towns.get(key, [])
            self.nation_stats[key] = {
                "towns": len(ts),
                "claims": sum(int(t.get("claimSize") or 0) for t in ts),
                "assets": num(n.get("balance")) + sum(self.town_assets.get(t["name"].lower(), 0) for t in ts),
            }

        self.res_by_balance = sorted(residents, key=lambda r: -num(r.get("balance")))
        self.res_rank = {r["name"].lower(): i + 1 for i, r in enumerate(self.res_by_balance)}
        self.town_rank = {t["name"].lower(): i + 1 for i, t in enumerate(sorted(towns, key=lambda t: -num(t.get("balance"))))}
        self.nation_rank = {n["name"].lower(): i + 1 for i, n in enumerate(sorted(nations, key=lambda n: -num(n.get("balance"))))}

        res_cash = sum(num(r.get("balance")) for r in residents)
        town_cash = sum(num(t.get("balance")) for t in towns)
        nation_cash = sum(num(n.get("balance")) for n in nations)
        balances = sorted(num(r.get("balance")) for r in residents)
        median = balances[len(balances) // 2] if balances else 0
        richest = self.res_by_balance[0] if self.res_by_balance else None
        self.summary = {
            "residents": len(residents),
            "towns": len(towns),
            "nations": len(nations),
            "online": len(online),
            "totalCash": res_cash + town_cash + nation_cash,
            "residentCash": res_cash,
            "townCash": town_cash,
            "nationCash": nation_cash,
            "avgBalance": res_cash / len(residents) if residents else 0,
            "medianBalance": median,
            "maxBalance": num(richest.get("balance")) if richest else 0,
            "richest": richest.get("name") if richest else None,
            "claims": sum(int(t.get("claimSize") or 0) for t in towns),
            "townless": sum(1 for r in residents if not r.get("town")),
            "fetchedAt": fetched_at,
        }

    # ---- 직렬화 도우미

    def res_brief(self, r: dict) -> dict:
        return {
            "name": r.get("name"),
            "town": r.get("town") or "",
            "nation": r.get("nation") or "",
            "balance": num(r.get("balance")),
            "townRanks": r.get("townRanks") or "",
            "nationRanks": r.get("nationRanks") or "",
            "title": r.get("title") or "",
            "surname": r.get("surname") or "",
            "lastOnline": r.get("lastOnline") or 0,
            "online": (r.get("name") or "").lower() in self.online_set,
        }

    def town_row(self, t: dict) -> dict:
        key = t["name"].lower()
        return {
            "name": t["name"],
            "mayor": t.get("mayor") or "",
            "nation": t.get("nation") or "",
            "members": int(t.get("memberCount") or 0),
            "balance": num(t.get("balance")),
            "claims": int(t.get("claimSize") or 0),
            "assets": self.town_assets.get(key, 0),
            "registered": t.get("registered") or 0,
            "online": sum(1 for r in self.town_members.get(key, []) if r["name"].lower() in self.online_set),
        }

    def nation_row(self, n: dict) -> dict:
        key = n["name"].lower()
        st = self.nation_stats.get(key, {})
        return {
            "name": n["name"],
            "leader": n.get("leader") or "",
            "capital": n.get("capital") or "",
            "members": int(n.get("memberCount") or 0),
            "towns": st.get("towns", 0),
            "balance": num(n.get("balance")),
            "claims": st.get("claims", 0),
            "assets": st.get("assets", 0),
            "registered": n.get("registered") or 0,
        }


# --------------------------------------------------------------------------- 저장소


def compact_snapshot(towns, nations, residents) -> dict:
    """활동 기록 비교에 쓰는 최소 필드만 남긴 스냅샷."""
    return {
        "r": {
            r["name"]: [
                r.get("town") or "",
                r.get("nation") or "",
                r.get("townRanks") or "",
                r.get("nationRanks") or "",
                r.get("title") or "",
                r.get("surname") or "",
                renames.sid(r.get("uuid")),  # 이름이 바뀌어도 같은 주민으로 알아보기 위한 ID
            ]
            for r in residents
            if r.get("name")
        },
        "t": {t["name"]: [t.get("mayor") or "", t.get("nation") or "", renames.sid(t.get("uuid"))]
              for t in towns if t.get("name")},
        "n": {
            n["name"]: [
                n.get("leader") or "",
                ",".join(sorted(split_list(n.get("allies")))),
                ",".join(sorted(split_list(n.get("enemies")))),
                renames.sid(n.get("uuid")),
            ]
            for n in nations
            if n.get("name")
        },
    }


def diff_snapshots(prev: dict, cur: dict, t: int) -> list[dict]:
    events: list[dict] = []

    def ev(typ, r=None, tw=(), na=(), frm=None, to=None, v=None, v2=None):
        e = {"t": t, "type": typ}
        if r:
            e["r"] = r
        tw = [x for x in tw if x]
        na = [x for x in na if x]
        if tw:
            e["tw"] = tw
        if na:
            e["na"] = na
        if frm is not None:
            e["from"] = frm
        if to is not None:
            e["to"] = to
        if v is not None:
            e["v"] = v
        if v2 is not None:
            e["v2"] = v2
        events.append(e)

    pn, cn = prev["n"], cur["n"]
    for name, (leader, *_) in cn.items():
        if name not in pn:
            ev("nation_new", r=leader, na=[name])
        elif pn[name][0] != leader:
            ev("nation_leader", na=[name], frm=pn[name][0], to=leader)
    for name in pn:
        if name not in cn:
            ev("nation_gone", na=[name])

    # 동맹/적대 변화. 예전 스냅샷에는 이 필드가 없으므로 양쪽 모두 있을 때만 비교한다.
    if pn and all(len(v) >= 3 for v in pn.values()):
        def ally_pairs(snap):
            return {tuple(sorted((a, b))) for a, v in snap.items() for b in split_list(v[1]) if b in snap and b != a}

        def enemy_pairs(snap):
            return {(a, b) for a, v in snap.items() for b in split_list(v[2]) if b in snap and b != a}

        p_al, c_al = ally_pairs(pn), ally_pairs(cn)
        for a, b in sorted(c_al - p_al):
            ev("nation_ally", na=[a, b])
        for a, b in sorted(p_al - c_al):
            if a in cn and b in cn:  # 국가가 사라져 끊긴 동맹은 nation_gone 으로 충분하다
                ev("nation_unally", na=[a, b])
        p_en, c_en = enemy_pairs(pn), enemy_pairs(cn)
        for a, b in sorted(c_en - p_en):
            ev("nation_enemy", na=[a, b])
        for a, b in sorted(p_en - c_en):
            if a in cn and b in cn:
                ev("nation_unenemy", na=[a, b])

    pt, ct = prev["t"], cur["t"]
    town_nation_changed = set()
    for name, (mayor, nation, *_) in ct.items():
        if name not in pt:
            ev("town_new", r=mayor, tw=[name], na=[nation])
            continue
        p_mayor, p_nation = pt[name][:2]
        if p_mayor != mayor:
            ev("town_mayor", tw=[name], frm=p_mayor, to=mayor)
        if p_nation != nation:
            town_nation_changed.add(name)
            ev("town_nation", tw=[name], na=[p_nation, nation], frm=p_nation, to=nation)
    for name in pt:
        if name not in ct:
            ev("town_gone", tw=[name])

    pr = prev["r"]
    for name, cur_r in cur["r"].items():
        town, nation, t_ranks, n_ranks, title, surname = cur_r[:6]
        p = pr.get(name)
        if p is None:
            ev("resident_new", r=name, tw=[town], na=[nation])
            continue
        p_town, p_nation, p_tranks, p_nranks, p_title, p_surname = p[:6]
        if p_town != town:
            if not p_town:
                ev("town_join", r=name, tw=[town], to=town)
            elif not town:
                ev("town_leave", r=name, tw=[p_town], frm=p_town)
            else:
                ev("town_move", r=name, tw=[p_town, town], frm=p_town, to=town)
        # 마을이 통째로 국가를 옮긴 경우는 town_nation 하나로 충분하다.
        if p_nation != nation and not (p_town == town and town in town_nation_changed):
            if not p_nation:
                ev("nation_join", r=name, na=[nation], to=nation)
            elif not nation:
                ev("nation_leave", r=name, na=[p_nation], frm=p_nation)
            else:
                ev("nation_move", r=name, na=[p_nation, nation], frm=p_nation, to=nation)
        if p_town == town and town and p_tranks != t_ranks:
            ev("town_rank", r=name, tw=[town], v=t_ranks, v2=p_tranks)
        if p_nation == nation and nation and p_nranks != n_ranks:
            ev("nation_rank", r=name, na=[nation], v=n_ranks, v2=p_nranks)
        if (p_title, p_surname) != (title, surname):
            ev("title", r=name, v=title, v2=surname)
    return events


class Store:
    def __init__(self):
        DATA.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.snap: Snapshot | None = None
        self.raw: dict[str, list] = {}
        self.etags: dict[str, str] = {}
        self.online: list[str] = []
        self.last_error: str | None = None
        self.last_attempt = 0
        self.next_refresh = 0
        self.renames = renames.empty()  # 이번 수집에서 이름이 바뀐 주민·마을·국가 {종류: {옛: 새}}

        self.prev = self._load_json(DATA / "snapshot.json")
        self.events = self._load_jsonl(DATA / "events.jsonl")
        if len(self.events) > EVENTS_KEEP:
            self.events = self.events[-EVENTS_KEEP:]
            self._rewrite_jsonl(DATA / "events.jsonl", self.events)
        cutoff = now_ms() - HISTORY_KEEP_MS
        history = self._load_jsonl(DATA / "history.jsonl")
        self.history = [h for h in history if h.get("t", 0) >= cutoff]
        if len(self.history) != len(history):
            self._rewrite_jsonl(DATA / "history.jsonl", self.history)
        log(f"기록 불러옴: 활동 {len(self.events)}건, 차트 {len(self.history)}포인트")

    # ---- 파일

    @staticmethod
    def _load_json(path: Path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except Exception as e:
            log(f"{path.name} 읽기 실패: {e}")
            return None

    @staticmethod
    def _load_jsonl(path: Path) -> list:
        out = []
        try:
            with path.open(encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            out.append(json.loads(line))
                        except json.JSONDecodeError:
                            pass
        except FileNotFoundError:
            pass
        return out

    @staticmethod
    def _rewrite_jsonl(path: Path, rows: list):
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(tmp, path)

    @staticmethod
    def _append_jsonl(path: Path, rows: list):
        if not rows:
            return
        with path.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")

    @staticmethod
    def _write_json(path: Path, obj):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=0, separators=(",", ":"), sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)

    # ---- 수집

    def refresh(self) -> float | None:
        """한 번 수집한다. 업스트림이 Retry-After 를 주면 그 초를 돌려준다."""
        self.last_attempt = now_ms()
        lists: dict[str, list] = {}
        for kind in ("town", "nation", "resident"):
            progress.step(kind)
            st, payload, etag, retry = upstream_get(f"/{kind}/bulk", self.etags.get(kind))
            if st == 304 and kind in self.raw:
                lists[kind] = self.raw[kind]
                progress.note(kind, "바뀐 것 없음")
            elif st == 200 and isinstance(payload, dict) and payload.get("status") == "SUCCESS":
                lists[kind] = payload.get("data") or []
                self.raw[kind] = lists[kind]
                if etag:
                    self.etags[kind] = etag
            else:
                self.last_error = f"/{kind}/bulk {st or '연결 실패'}: {upstream_error_message(payload)}"
                log("수집 실패", self.last_error)
                progress.note(kind, self.last_error[:120])
                return float(retry) if retry and str(retry).isdigit() else None

        progress.step("online")
        st, payload, _, _ = upstream_get("/online", timeout=30)
        if st == 200 and isinstance(payload, dict) and payload.get("status") == "SUCCESS":
            self.online = list((payload.get("data") or {}).get("players") or [])
        else:
            log(f"/online 실패({st}), 이전 접속자 목록 유지")

        t = now_ms()
        (towns, dt), (nations, dn), (residents, dr) = (dedupe(lists[k]) for k in ("town", "nation", "resident"))
        if dt or dn or dr:
            log(f"중복 항목 정리: 마을 {dt}, 국가 {dn}, 주민 {dr}")
        fixed = fix_towns(towns, residents, self.prev)
        if fixed:
            log(f"소속 마을 이름을 바로잡은 주민 {fixed}명")
        snap = Snapshot(towns, nations, residents, self.online, t)
        cur = compact_snapshot(towns, nations, residents)

        new_events: list[dict] = []
        rename_events: list[dict] = []
        self.renames = renames.empty()
        if self.prev:
            ren = renames.detect(self.prev, cur)
            if renames.any_renamed(ren):
                self.renames = ren
                renames.apply_snapshot(self.prev, ren)
                if sum(renames.apply_event(e, ren) for e in self.events):
                    self._rewrite_jsonl(DATA / "events.jsonl", self.events)
                rename_events = renames.events(ren, t)
                for e in rename_events:
                    log(f"이름 바뀜: {e['from']} → {e['to']}")
        if self.prev:
            shrink = (
                len(cur["r"]) < len(self.prev["r"]) * 0.95
                or len(cur["t"]) < len(self.prev["t"]) * 0.9
                or len(cur["n"]) < len(self.prev["n"]) * 0.9
            )
            if shrink:
                # 업스트림이 일부만 돌려준 것으로 보고 비교를 건너뛴다(대량 '탈퇴' 오탐 방지).
                log("데이터가 크게 줄어 이번 회차의 활동 비교를 건너뜁니다")
            else:
                new_events = diff_snapshots(self.prev, cur, t)
                self.prev = cur
                self._write_json(DATA / "snapshot.json", cur)
        else:
            self.prev = cur
            self._write_json(DATA / "snapshot.json", cur)

        s = snap.summary
        point = {
            "t": t,
            "total": round(s["totalCash"], 2),
            "res": round(s["residentCash"], 2),
            "town": round(s["townCash"], 2),
            "nation": round(s["nationCash"], 2),
            "online": s["online"],
            "residents": s["residents"],
            "towns": s["towns"],
            "nations": s["nations"],
        }
        with self.lock:
            self.snap = snap
            new_events = rename_events + new_events
            self.events.extend(new_events)
            if len(self.events) > EVENTS_KEEP * 1.2:
                self.events = self.events[-EVENTS_KEEP:]
                self._rewrite_jsonl(DATA / "events.jsonl", self.events)
            else:
                self._append_jsonl(DATA / "events.jsonl", new_events)
            self.history.append(point)
            self._append_jsonl(DATA / "history.jsonl", [point])
        self.last_error = None
        log(f"수집 완료: 주민 {s['residents']:,} / 마을 {s['towns']} / 국가 {s['nations']} / 접속 {s['online']} / 새 활동 {len(new_events)}건")
        return None

    def run_forever(self):
        while True:
            try:
                retry = self.refresh()
            except Exception as e:
                self.last_error = repr(e)
                log("수집 중 예외", repr(e))
                retry = None
            wait = INTERVAL if self.snap else 60
            if retry:
                wait = max(wait if self.snap else 0, retry + 1)
            self.next_refresh = now_ms() + int(wait * 1000)
            time.sleep(wait)

    # ---- 조회

    def recent_events(self, pred=None, limit=50, offset: int = 0) -> list[dict]:
        """최신순으로 조건에 맞는 활동을 offset 건 건너뛰고 limit 건 돌려준다."""
        evs = self.events
        out = []
        skipped = 0
        for i in range(len(evs) - 1, -1, -1):
            e = evs[i]
            if pred is None or pred(e):
                if skipped < offset:
                    skipped += 1
                    continue
                out.append(e)
                if len(out) >= limit:
                    break
        return out

    def history_points(self, rng: str) -> list[dict]:
        days = RANGES.get(rng, 1)
        cutoff = now_ms() - days * DAY_MS
        pts = [h for h in self.history if h["t"] >= cutoff]
        if len(pts) <= CHART_POINTS:
            return pts
        # 시간 구간마다 마지막 포인트만 남긴다(값의 수준을 그대로 유지).
        t0, t1 = pts[0]["t"], pts[-1]["t"]
        width = (t1 - t0) / CHART_POINTS or 1
        out, bucket_of_last = [], None
        for p in pts:
            b = int((p["t"] - t0) / width)
            if b == bucket_of_last:
                out[-1] = p
            else:
                out.append(p)
                bucket_of_last = b
        return out
