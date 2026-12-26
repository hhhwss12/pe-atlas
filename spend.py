"""
감시 동맹체(alliances.json 에서 "watch": true) 국민의 돈 쓰임새를 추정한다. 관리자 페이지 전용.

API 는 누가 무엇을 샀는지 직접 알려주지 않는다. 그래서 수집할 때마다(10분) 직전 상태와 비교해 추정한다.

- 주민 잔고가 줄면 그 금액과 정확히 같은 것을 찾는다.
  1. 그 사이 거래소 거래(/auction/transactions/list) 중 같은 가격 → 거래소 구매
  2. 자기 마을/국가 금고가 같은 금액만큼 늘었음 → 금고 입금
  3. 다른 주민 잔고가 같은 금액만큼 늘었음 → 송금(받은 사람)
  4. 거래 두세 건의 합이 같음 → 거래소 구매(여러 개), 두 사람이 받은 합이 같음 → 송금(여러 명)
  5. 새 마을/국가의 시장·지도자가 됨 → 마을·국가 창설
  6. 같은 회차에 거래소에 매물을 새로 올렸고 금액이 작음 → 매물 등록 비용
  7. 한 마을 주민 대부분의 잔고가 한꺼번에 줆 → 세금·유지비
  8. PC 가 꺼져 있다 켜져서 비교 간격이 30분을 넘음 → 공백 기간 지출(여러 일이 섞임)
  9. 소수점 없는 금액 → 정가 지출(서버 상점·명령어 비용 등으로 추정)
  10. 그 밖 → 기타 지출
- 거래소 매물(/auction/list)이 만료 전에 사라지고 같은 가격·종류의 거래가 생기면 → 판매(판 사람을 앎)
- 감시 마을의 클레임이 늘면 → 땅 확장

기록은 이 PC 의 admin-spend.jsonl(30일), 직전 상태는 admin-spend-state.json 에 두고 GitHub 에 올리지 않는다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import core
import renames
import strategic
from core import Snapshot, log, num

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "admin-spend-state.json"
LOG_FILE = ROOT / "admin-spend.jsonl"
DAY = 86_400_000
KEEP_DAYS = 30
MIN_AMOUNT = 10  # 이보다 작은 변화는 무시
SPEND_KINDS = ("buy", "pay", "town_deposit", "nation_deposit", "found", "fee", "tax", "shop", "gap", "other")
GAP_MS = 30 * 60 * 1000  # 비교 간격이 이보다 길면 공백 기간으로 본다
TAX_SHARE = 0.6  # 마을 주민 중 이 비율 이상이 한꺼번에 돈이 줄면 세금·유지비로 본다
STATE_VERSION = 2


def _fetch(path: str):
    status, payload, _, _ = core.upstream_get(path, timeout=60)
    if status == 200 and isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    log(f"{path} 를 받지 못했습니다 (HTTP {status}): {core.upstream_error_message(payload)}")
    return None


_COLOR = re.compile(r"[§&][0-9a-fk-orx]", re.I)


def item_brief(info) -> dict:
    if not isinstance(info, dict):
        return {"name": "알 수 없는 물건", "type": "", "amount": 1}
    typ = str(info.get("type") or "").replace("minecraft:", "")
    custom = _COLOR.sub("", str(info.get("displayName") or "")).replace("§", "").strip()
    out = {"name": custom or typ.replace("_", " "), "type": typ, "amount": int(info.get("amount") or 1)}
    if custom:
        out["customName"] = custom  # 이름이 붙은 물건(커스텀 아이템 포함)
    ench = info.get("enchants") or []
    if ench:
        out["ench"] = [f"{str(e.get('id', '')).replace('minecraft:', '')} {e.get('level', '')}".strip() for e in ench[:4]]
    return out


def _same(a: float, b: float) -> bool:
    return abs(a - b) < 0.011


def _members(s: Snapshot, alliances: list[dict]):
    """감시 동맹체 국민: 이름 → (동맹체, 국가, 마을), 감시 마을: 이름 → (동맹체, 국가)"""
    people, towns = {}, {}
    for a in alliances:
        if not a.get("watch"):
            continue
        for row in a["nations"]:
            for t in s.nation_towns.get(row["name"].lower(), []):
                towns[t["name"]] = (a["name"], row["name"])
                for r in s.town_members.get(t["name"].lower(), []):
                    people[r["name"]] = (a["name"], row["name"], t["name"])
    return people, towns


def _load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _follow_renames(prev: dict, ren: dict) -> None:
    """이름만 바뀐 주민·마을·국가를 새로 생기거나 돈이 사라진 것으로 보지 않게 직전 상태의 이름을 바꾸고,
    쌓인 지출·거래 기록의 옛 이름도 새 이름으로 바꿔 한 사람의 기록이 이어지게 한다."""
    for key, k in (("bal", "r"), ("town", "t"), ("nat", "n")):
        d = prev.get(key) or {}
        out = {}
        for name, v in d.items():
            new = ren[k].get(name, name)
            out[new if new == name or new not in d else name] = v  # 새 이름이 이미 있으면 그대로 둔다
        prev[key] = out
    for it in (prev.get("list") or {}).values():
        it["s"] = ren["r"].get(it.get("s"), it.get("s"))
    for path in (LOG_FILE, strategic.TRADES_FILE):
        if not path.exists():
            continue
        lines, changed = [], False
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            new = renames.apply_admin(row, ren)
            changed |= new != row
            lines.append(json.dumps(new, ensure_ascii=False, separators=(",", ":")))
        if changed:
            _save(path, "".join(x + "\n" for x in lines))


def track(s: Snapshot, alliances: list[dict], now: int, ren: dict | None = None) -> tuple[list[dict], list[dict]]:
    """이번 수집분을 비교해 기록에 더한다. (감시 동맹 돈 흐름 30일, 전략 물자 거래 60일) 를 돌려준다."""
    people, watch_towns = _members(s, alliances)
    nation_alliance = {r["name"]: a["name"] for a in alliances for r in a["nations"]}
    listings = _fetch("/auction/list")
    txs = _fetch("/auction/transactions/list")

    cur_bal = {r["name"]: round(num(r.get("balance")), 2) for r in s.residents.values()}
    cur_town = {t["name"]: [round(num(t.get("balance")), 2), int(t.get("claimSize") or 0)] for t in s.towns.values()}
    cur_nat = {n["name"]: round(num(n.get("balance")), 2) for n in s.nations.values()}
    cur_list = None
    if listings is not None:
        cur_list = {
            str(x.get("id")): {"s": x.get("sellerName") or "", "p": num(x.get("price")),
                               "x": x.get("expire_at") or 0, "i": item_brief(x.get("itemInfo"))}
            for x in listings if x.get("id")
        }

    prev = _load_state()
    if prev and renames.any_renamed(ren):
        _follow_renames(prev, ren)
    events: list[dict] = []
    trades: list[dict] = []
    seen_tx = set(prev.get("txSeen", [])) if prev else set()
    if prev and prev.get("t", 0) < now:
        events, new_tx, tx_seller, drops_all = _compare(s, prev, now, people, watch_towns, cur_bal, cur_town,
                                                        cur_nat, cur_list, txs, seen_tx)
        trades = strategic.record(new_tx, tx_seller, drops_all, s, nation_alliance, now, item_brief)

    if txs is not None:
        seen_tx |= {t["id"] for t in txs if "id" in t}
    state = {
        "v": STATE_VERSION,
        "start": (prev or {}).get("start", now),  # 추적을 시작한 시각
        "t": now,
        "bal": cur_bal,
        "town": cur_town,
        "nat": cur_nat,
        # 매물을 못 받은 회차에는 직전 매물을 그대로 둬서 다음 비교에 쓴다.
        "list": cur_list if cur_list is not None else (prev or {}).get("list", {}),
        "txSeen": sorted(seen_tx)[-2000:],
    }
    _save(STATE_FILE, json.dumps(state, ensure_ascii=False, separators=(",", ":")))

    rows = []
    if LOG_FILE.exists():
        for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if now - e.get("t", 0) <= KEEP_DAYS * DAY:
                rows.append(e)
    if (prev or {}).get("v", 1) < STATE_VERSION:
        _relabel_old(rows, s)
    rows.extend(events)
    _save(LOG_FILE, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in rows))
    trade_rows = strategic.append(trades, now)
    if events or trades:
        log(f"감시 동맹 돈 흐름 {len(events)}건, 전략 물자 거래 {len(trades)}건 기록")
    return rows, trade_rows


def _compare(s, prev, now, people, watch_towns, cur_bal, cur_town, cur_nat, cur_list, txs, seen_tx):
    events: list[dict] = []
    pbal, ptown, pnat = prev.get("bal", {}), prev.get("town", {}), prev.get("nat", {})
    gap_min = round((now - prev.get("t", now)) / 60000) if now - prev.get("t", now) > GAP_MS else 0

    # 이번에 새로 보인 거래소 거래
    new_tx = [t for t in (txs or []) if t.get("id") not in seen_tx]
    tx_used: set = set()

    # 만료 전에 사라진 매물 → 팔렸을 가능성. 같은 가격·종류의 새 거래와 짝지어 판 사람을 붙인다.
    tx_seller: dict = {}
    if cur_list is not None:
        for lid, it in (prev.get("list") or {}).items():
            if lid in cur_list or (it.get("x") or 0) <= now:
                continue
            for t in new_tx:
                if t["id"] in tx_seller:
                    continue
                ti = item_brief(t.get("itemInfo"))
                if _same(num(t.get("price")), it["p"]) and ti["type"] == it["i"].get("type"):
                    tx_seller[t["id"]] = it["s"]
                    break

    # 잔고가 늘어난/준 사람: 금액 → 이름들 (송금 받은 사람, 거래소에서 산 사람 찾기)
    rises: dict = {}
    drops_all: dict = {}
    for name, b in cur_bal.items():
        if name in pbal:
            d = round(b - pbal[name], 2)
            if d >= MIN_AMOUNT:
                rises.setdefault(d, []).append(name)
            elif d <= -MIN_AMOUNT:
                drops_all.setdefault(-d, []).append(name)

    def rose(cur, prv, key, amt):
        if key not in cur or key not in prv:
            return False
        c = cur[key][0] if isinstance(cur[key], list) else cur[key]
        p = prv[key][0] if isinstance(prv[key], list) else prv[key]
        return _same(c - p, amt)

    def base(name):
        a, n, t = people[name]
        return {"t": now, "a": a, "r": name, "n": n, "town": t}

    # 판매: 감시 국민이 판 매물
    for t in new_tx:
        seller = tx_seller.get(t["id"])
        if seller in people:
            e = base(seller)
            e.update(kind="sell", amt=num(t.get("price")), item=item_brief(t.get("itemInfo")))
            events.append(e)

    # 지출: 잔고가 준 감시 국민
    drops = []
    for name in people:
        if name in pbal and name in cur_bal:
            d = cur_bal[name] - pbal[name]
            if d <= -MIN_AMOUNT:
                drops.append((name, round(-d, 2)))
    drops.sort(key=lambda x: -x[1])

    # 한 마을 주민 대부분이 한꺼번에 돈이 줄면 세금·유지비(새 날 정산)로 본다.
    dropped_by_town: dict = {}
    for name, _ in drops:
        dropped_by_town[people[name][2]] = dropped_by_town.get(people[name][2], 0) + 1
    tax_towns = {t for t, n in dropped_by_town.items()
                 if len(s.town_members.get(t.lower(), [])) >= 3 and n >= len(s.town_members[t.lower()]) * TAX_SHARE}
    # 이번에 새로 생긴 마을·국가의 시장·지도자
    founders: dict = {}
    for tname in cur_town:
        if ptown and tname not in ptown:
            t = s.towns.get(tname.lower())
            if t and t.get("mayor"):
                founders[t["mayor"]] = ("town", tname)
    for nname in cur_nat:
        if pnat and nname not in pnat:
            n = s.nations.get(nname.lower())
            if n and n.get("leader"):
                founders[n["leader"]] = ("nation", nname)
    # 이번에 새로 올린 매물: 판매자 → [개수, 가격 합]
    new_list: dict = {}
    if cur_list is not None:
        old = prev.get("list") or {}
        for lid, it in cur_list.items():
            if lid not in old:
                v = new_list.setdefault(it["s"], [0, 0.0])
                v[0] += 1
                v[1] += it["p"]
    for name, amt in drops:
        e = base(name)
        e["amt"] = amt
        a_, nation, town = people[name]
        hit = next((t for t in new_tx if t["id"] not in tx_used and _same(num(t.get("price")), amt)), None)
        if hit:
            tx_used.add(hit["id"])
            e.update(kind="buy", item=item_brief(hit.get("itemInfo")))
            if tx_seller.get(hit["id"]):
                e["from"] = tx_seller[hit["id"]]
        elif rose(cur_town, ptown, town, amt):
            e["kind"] = "town_deposit"
        elif rose(cur_nat, pnat, nation, amt):
            e["kind"] = "nation_deposit"
        elif [x for x in rises.get(amt, []) if x != name]:
            to = [x for x in rises[amt] if x != name]
            e.update(kind="pay", to=to[:3])
            first = s.residents.get(to[0].lower())
            if first and first.get("nation"):
                e["toN"] = first["nation"]
            if len(to) > 1:
                e["ambiguous"] = True
        else:
            pair = None
            free = [t for t in new_tx if t["id"] not in tx_used]
            for i in range(len(free)):
                for j in range(i + 1, len(free)):
                    if _same(num(free[i].get("price")) + num(free[j].get("price")), amt):
                        pair = (free[i], free[j])
                        break
                if pair:
                    break
            if not pair and len(free) <= 40:  # 세 건
                for i in range(len(free)):
                    for j in range(i + 1, len(free)):
                        for k in range(j + 1, len(free)):
                            if _same(sum(num(x.get("price")) for x in (free[i], free[j], free[k])), amt):
                                pair = (free[i], free[j], free[k])
                                break
                        if pair:
                            break
                    if pair:
                        break
            split = None
            if not pair:  # 두 사람에게 나눠 보냄
                for r1, names1 in rises.items():
                    r2 = round(amt - r1, 2)
                    if r2 < MIN_AMOUNT or r2 < r1:
                        continue
                    a1 = [x for x in names1 if x != name]
                    a2 = [x for x in rises.get(r2, []) if x != name and x not in a1[:1]]
                    if len(a1) == 1 and len(a2) == 1:
                        split = (a1[0], a2[0])
                        break
            listed = new_list.get(name)
            if pair:
                tx_used.update(p["id"] for p in pair)
                e.update(kind="buy", item=item_brief(pair[0].get("itemInfo")),
                         items=[item_brief(p.get("itemInfo")) for p in pair])
            elif split:
                e.update(kind="pay", to=list(split), split=True)
                first = s.residents.get(split[0].lower())
                if first and first.get("nation"):
                    e["toN"] = first["nation"]
            elif name in founders:
                what, where = founders[name]
                e.update(kind="found", what=what, place=where)
            elif listed and amt <= listed[1] * 0.2:
                e.update(kind="fee", listed=listed[0], listedTotal=round(listed[1]))
            elif town in tax_towns:
                e["kind"] = "tax"
            elif gap_min:
                e.update(kind="gap", gapMin=gap_min)
            elif _is_round(amt):
                e["kind"] = "shop"
            else:
                e["kind"] = "other"
        events.append(e)

    # 땅 확장: 감시 마을의 클레임 증가
    for town, (a_, nation) in watch_towns.items():
        if town in cur_town and town in ptown:
            gain = cur_town[town][1] - ptown[town][1]
            if gain > 0:
                events.append({"t": now, "a": a_, "n": nation, "town": town, "kind": "claim", "chunks": gain,
                               "amt": round(ptown[town][0] - cur_town[town][0], 2)})
    return events, new_tx, tx_seller, drops_all


def _is_round(amt: float) -> bool:
    return abs(amt - round(amt)) < 0.005


def _relabel_old(rows: list[dict], s: Snapshot) -> None:
    """예전 방식으로 '기타'가 된 기록을 새 분류(세금·공백·정가)로 다시 나눈다. 한 번만 한다."""
    times = sorted({e["t"] for e in rows})
    gap_t = {t for a, t in zip(times, times[1:]) if t - a > GAP_MS}
    count: dict = {}
    for e in rows:
        if e.get("kind") == "other":
            count[(e["t"], e.get("town"))] = count.get((e["t"], e.get("town")), 0) + 1
    for e in rows:
        if e.get("kind") != "other":
            continue
        members = len(s.town_members.get((e.get("town") or "").lower(), []))
        if members >= 3 and count[(e["t"], e.get("town"))] >= members * TAX_SHARE:
            e["kind"] = "tax"
        elif e["t"] in gap_t:
            e["kind"] = "gap"
        elif _is_round(e["amt"]):
            e["kind"] = "shop"


def summarize(rows: list[dict], alliance: dict, s: Snapshot, now: int) -> dict:
    """관리자 페이지에 보낼 동맹체별 돈 쓰임새 요약."""
    name = alliance["name"]
    mine = [e for e in rows if e.get("a") == name]

    def totals(since):
        out = {k: [0.0, 0] for k in SPEND_KINDS + ("sell",)}
        out["claim"] = [0, 0]
        for e in mine:
            if e["t"] < since:
                continue
            k = e["kind"]
            if k == "claim":
                out["claim"][0] += e.get("chunks", 0)
                out["claim"][1] += 1
            elif k in out:
                out[k][0] += e.get("amt", 0)
                out[k][1] += 1
        return {k: [round(v[0]), v[1]] for k, v in out.items()}

    week = [e for e in mine if e["t"] >= now - 7 * DAY]
    spend_week = [e for e in week if e["kind"] in SPEND_KINDS]

    spenders: dict = {}
    for e in spend_week:
        p = spenders.setdefault(e["r"], {"name": e["r"], "nation": e.get("n", ""), "total": 0.0, "by": {}})
        p["total"] += e["amt"]
        p["by"][e["kind"]] = round(p["by"].get(e["kind"], 0) + e["amt"])
    top_spenders = sorted(spenders.values(), key=lambda p: -p["total"])[:20]
    for p in top_spenders:
        p["total"] = round(p["total"])

    def item_table(kind):
        items: dict = {}
        for e in week:
            if e["kind"] != kind:
                continue
            for it in e.get("items") or [e.get("item") or {}]:
                key = it.get("name") or "?"
                row = items.setdefault(key, {"name": key, "type": it.get("type", ""), "count": 0, "qty": 0, "total": 0.0})
                row["count"] += 1
                row["qty"] += it.get("amount", 1)
                row["total"] += e["amt"] / max(1, len(e.get("items") or [1]))
        out = sorted(items.values(), key=lambda r: -r["total"])[:20]
        for r in out:
            r["total"] = round(r["total"])
        return out

    payees: dict = {}
    for e in week:
        if e["kind"] != "pay" or e.get("ambiguous"):
            continue
        to = e["to"][0]
        p = payees.setdefault(to, {"name": to, "nation": e.get("toN", ""), "total": 0.0, "count": 0})
        p["total"] += e["amt"]
        p["count"] += 1
    top_payees = sorted(payees.values(), key=lambda p: -p["total"])[:15]
    for p in top_payees:
        p["total"] = round(p["total"])

    claims: dict = {}
    for e in week:
        if e["kind"] == "claim":
            c = claims.setdefault(e["town"], {"town": e["town"], "nation": e.get("n", ""), "chunks": 0})
            c["chunks"] += e.get("chunks", 0)

    member_nations = {r["name"] for r in alliance["nations"]}
    listings = []
    state = _load_state() or {}
    for it in (state.get("list") or {}).values():
        r = s.residents.get((it.get("s") or "").lower())
        if r and (r.get("nation") or "") in member_nations:
            listings.append({"seller": it["s"], "nation": r.get("nation"), "price": round(it["p"]),
                             "expire": it.get("x"), "item": it["i"]})
    listings.sort(key=lambda x: -x["price"])

    # 정가·기타 지출의 같은 금액 반복: 상점 가격·명령어 비용을 알아보는 데 쓴다.
    amounts: dict = {}
    for e in week:
        if e["kind"] in ("shop", "other"):
            a = amounts.setdefault(e["amt"], {"amt": e["amt"], "kind": e["kind"], "count": 0, "people": set()})
            a["count"] += 1
            a["people"].add(e["r"])
    rep = sorted((a for a in amounts.values() if a["count"] >= 2), key=lambda a: (-a["count"], -a["amt"]))[:15]
    for a in rep:
        a["people"] = sorted(a["people"])[:5]

    return {
        "since": state.get("start"),
        "amounts": rep,
        "day": totals(now - DAY),
        "week": totals(now - 7 * DAY),
        "topSpenders": top_spenders,
        "bought": item_table("buy"),
        "sold": item_table("sell"),
        "payees": top_payees,
        "claims": sorted(claims.values(), key=lambda c: -c["chunks"])[:15],
        "listings": listings[:100],
        "recent": sorted(mine, key=lambda e: -e["t"])[:200],
    }
