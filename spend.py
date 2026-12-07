"""
감시 동맹체(alliances.json 에서 "watch": true) 국민의 돈 쓰임새를 추정한다. 관리자 페이지 전용.

API 는 누가 무엇을 샀는지 직접 알려주지 않는다. 그래서 수집할 때마다(10분) 직전 상태와 비교해 추정한다.

- 주민 잔고가 줄면 그 금액과 정확히 같은 것을 찾는다.
  1. 그 사이 거래소 거래(/auction/transactions/list) 중 같은 가격 → 거래소 구매
  2. 자기 마을/국가 금고가 같은 금액만큼 늘었음 → 금고 입금
  3. 다른 주민 잔고가 같은 금액만큼 늘었음 → 송금(받은 사람)
  4. 거래 두 건의 합이 같음 → 거래소 구매(여러 개)
  5. 그 밖 → 기타 지출(상점, 세금, 명령어 비용 등)
- 거래소 매물(/auction/list)이 만료 전에 사라지고 같은 가격·종류의 거래가 생기면 → 판매(판 사람을 앎)
- 감시 마을의 클레임이 늘면 → 땅 확장

기록은 이 PC 의 admin-spend.jsonl(30일), 직전 상태는 admin-spend-state.json 에 두고 GitHub 에 올리지 않는다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import core
import strategic
from core import Snapshot, log, num

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "admin-spend-state.json"
LOG_FILE = ROOT / "admin-spend.jsonl"
DAY = 86_400_000
KEEP_DAYS = 30
MIN_AMOUNT = 10  # 이보다 작은 변화는 무시
SPEND_KINDS = ("buy", "pay", "town_deposit", "nation_deposit", "other")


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


def track(s: Snapshot, alliances: list[dict], now: int) -> tuple[list[dict], list[dict]]:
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
    rows.extend(events)
    _save(LOG_FILE, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in rows))
    trade_rows = strategic.append(trades, now)
    if events or trades:
        log(f"감시 동맹 돈 흐름 {len(events)}건, 전략 물자 거래 {len(trades)}건 기록")
    return rows, trade_rows


def _compare(s, prev, now, people, watch_towns, cur_bal, cur_town, cur_nat, cur_list, txs, seen_tx):
    events: list[dict] = []
    pbal, ptown, pnat = prev.get("bal", {}), prev.get("town", {}), prev.get("nat", {})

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
            if pair:
                tx_used.update(p["id"] for p in pair)
                e.update(kind="buy", item=item_brief(pair[0].get("itemInfo")),
                         items=[item_brief(p.get("itemInfo")) for p in pair])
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

    return {
        "since": state.get("start"),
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
