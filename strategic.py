"""
전략 물자(광물 자원·군수 물자) 거래 추적. 관리자 페이지 전용.

거래소 거래(/auction/transactions/list)에는 가격·시각·물건만 있다. spend.py 가 10분마다 만든 비교 결과로
- 판 사람: 만료 전에 사라진 매물 중 같은 가격·종류인 것
- 산 사람: 그 사이 잔고가 거래 가격과 정확히 같은 만큼 준 주민(한 명일 때 확정, 여럿이면 후보)
을 붙여 admin-trades.jsonl(이 PC 에만 둠, 60일)에 쌓는다.

분류: 이름(displayName)에 키워드가 있거나, 이름이 없는 바닐라 아이템이면 종류(type)로 판단한다.
"""
from __future__ import annotations

import json
from pathlib import Path

from core import Snapshot, num

ROOT = Path(__file__).resolve().parent
TRADES_FILE = ROOT / "admin-trades.jsonl"
DAY = 86_400_000
KEEP_DAYS = 60

# (분류, 품목, 이름 키워드, 바닐라 종류: 기본 단위로 환산할 배수)
MINERALS = [
    ("다이아몬드", ["다이아"], {"diamond": 1, "diamond_block": 9, "diamond_ore": 1, "deepslate_diamond_ore": 1}),
    ("네더라이트", ["네더라이트"], {"netherite_ingot": 1, "netherite_block": 9, "netherite_scrap": 0.25, "ancient_debris": 0.25}),
    ("철", ["철광석", "철괴", "철 주괴"], {"iron_ingot": 1, "iron_block": 9, "raw_iron": 1, "raw_iron_block": 9,
                                   "iron_ore": 1, "deepslate_iron_ore": 1, "iron_nugget": 1 / 9}),
    ("금", ["금광석", "금괴", "금 주괴"], {"gold_ingot": 1, "gold_block": 9, "raw_gold": 1, "raw_gold_block": 9,
                                   "gold_ore": 1, "deepslate_gold_ore": 1, "nether_gold_ore": 1, "gold_nugget": 1 / 9}),
    ("에메랄드", ["에메랄드"], {"emerald": 1, "emerald_block": 9, "emerald_ore": 1, "deepslate_emerald_ore": 1}),
    ("구리", ["구리"], {"copper_ingot": 1, "copper_block": 9, "raw_copper": 1, "raw_copper_block": 9, "copper_ore": 1}),
    ("석탄", ["석탄"], {"coal": 1, "coal_block": 9, "coal_ore": 1, "deepslate_coal_ore": 1}),
    ("레드스톤", ["레드스톤"], {"redstone": 1, "redstone_block": 9, "redstone_ore": 1}),
    ("청금석", ["청금석"], {"lapis_lazuli": 1, "lapis_block": 9, "lapis_ore": 1}),
]
MILITARY = [
    ("군함", ["군함"], {}),
    ("함포", ["함포"], {}),
    ("머스킷", ["머스킷", "머스켓"], {}),
    ("피스톨", ["피스톨", "권총"], {}),
    ("납탄", ["납탄"], {}),
    ("대포·포탄", ["대포", "포탄"], {}),
    ("탄약", ["탄약", "화살탄"], {}),
    ("다이너마이트", ["다이너마이트"], {"tnt": 1}),
    ("화약", ["화약"], {"gunpowder": 1}),
]
CATEGORIES = [("mineral", "광물 자원", MINERALS), ("military", "군수 물자", MILITARY)]
# 이름에 키워드가 있어도 물자가 아닌 것(예: "네더라이트 갑옷 포인트 수리권")
EXCLUDE_WORDS = ["수리권", "교환권", "응모권", "이용권", "롤백권", "쿠폰"]
CATEGORY_LABEL = {k: label for k, label, _ in CATEGORIES}


def classify(item: dict):
    """item_brief() 결과 → (분류, 품목, 기본 단위 수량) 또는 None."""
    name = (item.get("customName") or "").replace(" ", "")
    typ = item.get("type") or ""
    amount = item.get("amount") or 1
    if name and any(w in name for w in EXCLUDE_WORDS):
        return None
    for cat, _, groups in CATEGORIES:  # 이름 키워드가 먼저
        for key, words, _types in groups:
            if name and any(w.replace(" ", "") in name for w in words):
                return cat, key, amount * _types.get(typ, 1)
    if name:  # 이름이 붙은 다른 물건(커스텀 아이템)은 바닐라 종류로 보지 않는다
        return None
    for cat, _, groups in CATEGORIES:
        for key, _words, types in groups:
            if typ in types:
                return cat, key, amount * types[typ]
    return None


def record(new_tx: list, tx_seller: dict, drops_by_amount: dict, s: Snapshot,
           nation_alliance: dict, now: int, item_brief) -> list[dict]:
    """이번에 새로 보인 거래 중 전략 물자만 골라 판 사람·산 사람을 붙인다."""
    out = []

    def who(name):
        r = s.residents.get((name or "").lower())
        nation = (r.get("nation") or "") if r else ""
        return {"name": name, "nation": nation, "alliance": nation_alliance.get(nation, "")}

    for t in new_tx:
        item = item_brief(t.get("itemInfo"))
        c = classify(item)
        if not c:
            continue
        cat, key, units = c
        price = num(t.get("price"))
        e = {"id": t["id"], "t": t.get("transaction_date") or now, "seen": now, "cat": cat, "key": key,
             "price": round(price, 2), "units": round(units, 4), "item": item}
        seller = tx_seller.get(t["id"])
        if seller:
            e["seller"] = who(seller)
        cands = [n for n in drops_by_amount.get(round(price, 2), []) if n != seller]
        if len(cands) == 1:
            e["buyer"] = who(cands[0])
        elif cands:
            e["buyerCandidates"] = [who(n) for n in cands[:3]]
        out.append(e)
    return out


def append(rows_new: list[dict], now: int) -> list[dict]:
    rows = []
    if TRADES_FILE.exists():
        for line in TRADES_FILE.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if now - e.get("seen", 0) <= KEEP_DAYS * DAY:
                rows.append(e)
    have = {e["id"] for e in rows}
    rows.extend(e for e in rows_new if e["id"] not in have)
    tmp = TRADES_FILE.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in rows),
                   encoding="utf-8")
    tmp.replace(TRADES_FILE)
    return rows


def summarize(rows: list[dict], listings: dict, s: Snapshot, nation_alliance: dict, since, now: int,
              item_brief_classify=classify) -> dict:
    """관리자 '전략 물자' 화면에 보낼 요약."""
    week = [e for e in rows if now - e["t"] <= 7 * DAY]
    day = [e for e in week if now - e["t"] <= DAY]

    def agg(src, key_fn):
        out: dict = {}
        for e in src:
            k = key_fn(e)
            if not k:
                continue
            a = out.setdefault(k, {"count": 0, "units": 0.0, "total": 0.0})
            a["count"] += 1
            a["units"] += e["units"]
            a["total"] += e["price"]
        return out

    items = []
    for cat, label, groups in CATEGORIES:
        for key, _, _ in groups:
            mine = [e for e in rows if e["key"] == key]
            if not mine:
                continue
            w = [e for e in week if e["key"] == key]
            d = [e for e in day if e["key"] == key]
            unit = lambda lst: (sum(e["price"] for e in lst) / sum(e["units"] for e in lst)) if lst and sum(e["units"] for e in lst) else None
            # 하루 단위 평균 단가(최근 30일)
            daily: dict = {}
            for e in mine:
                if now - e["t"] <= 30 * DAY:
                    b = daily.setdefault(e["t"] // DAY, [0.0, 0.0])
                    b[0] += e["price"]
                    b[1] += e["units"]
            series = [[k * DAY, round(v[0] / v[1], 2)] for k, v in sorted(daily.items()) if v[1]]
            last = max(mine, key=lambda e: e["t"])
            items.append({
                "cat": cat, "key": key,
                "day": {"count": len(d), "units": round(sum(e["units"] for e in d), 2), "total": round(sum(e["price"] for e in d))},
                "week": {"count": len(w), "units": round(sum(e["units"] for e in w), 2), "total": round(sum(e["price"] for e in w))},
                "unitDay": unit(d) and round(unit(d), 2),
                "unitWeek": unit(w) and round(unit(w), 2),
                "last": {"t": last["t"], "price": last["price"], "units": last["units"], "item": last["item"]},
                "series": series,
            })

    def party_table(role):
        out: dict = {}
        for e in week:
            p = e.get(role)
            if not p:
                continue
            a = out.setdefault(p["name"], {"name": p["name"], "nation": p["nation"], "alliance": p["alliance"],
                                           "count": 0, "total": 0.0, "keys": {}})
            a["count"] += 1
            a["total"] += e["price"]
            a["keys"][e["key"]] = a["keys"].get(e["key"], 0) + 1
        res = sorted(out.values(), key=lambda a: -a["total"])[:25]
        for a in res:
            a["total"] = round(a["total"])
        return res

    def group_table(field):
        out: dict = {}
        for e in week:
            for role in ("buyer", "seller"):
                p = e.get(role)
                if not p or not p.get(field):
                    continue
                a = out.setdefault(p[field], {"name": p[field], "buy": [0, 0.0], "sell": [0, 0.0], "keys": {}})
                side = "buy" if role == "buyer" else "sell"
                a[side][0] += 1
                a[side][1] += e["price"]
                a["keys"][e["key"]] = a["keys"].get(e["key"], 0) + 1
        res = sorted(out.values(), key=lambda a: -(a["buy"][1] + a["sell"][1]))[:25]
        for a in res:
            a["buy"][1] = round(a["buy"][1])
            a["sell"][1] = round(a["sell"][1])
        return res

    cur = []
    for it in (listings or {}).values():
        c = item_brief_classify(it.get("i") or {})
        if not c:
            continue
        r = s.residents.get((it.get("s") or "").lower())
        nation = (r.get("nation") or "") if r else ""
        cur.append({"cat": c[0], "key": c[1], "units": round(c[2], 4), "seller": it.get("s"), "nation": nation,
                    "alliance": nation_alliance.get(nation, ""), "price": round(it.get("p") or 0),
                    "expire": it.get("x"), "item": it.get("i")})
    cur.sort(key=lambda x: (x["cat"], x["key"], (x["price"] / x["units"]) if x["units"] else 0))

    known = sum(1 for e in week if e.get("buyer"))
    return {
        "since": since,
        "categories": [{"key": k, "label": label, "items": [g for g, _, _ in groups]} for k, label, groups in CATEGORIES],
        "items": items,
        "buyers": party_table("buyer"),
        "sellers": party_table("seller"),
        "nations": group_table("nation"),
        "alliances": group_table("alliance"),
        "listings": cur[:300],
        "recent": sorted(rows, key=lambda e: -e["t"])[:300],
        "weekCount": len(week),
        "weekBuyerKnown": known,
    }
