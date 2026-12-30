"""What past results say about buyers, winners and contracts that end soon.

Everything is counted from the saved public notices, and each record leads to its page.
The register does not hold direct awards below the limit, and reading back takes several updates, so
the numbers are always "in the saved notices" and never the whole market.
"""

import json
import re
import threading
from collections import OrderedDict, defaultdict
from datetime import date, timedelta
from statistics import median

from tender_ai.anac.market import buyer_key, create_market
from tender_ai.database.notices import rome_now
from tender_ai.matching.engine import NUTS_REGIONS

NAMES = (
    "procedure, lot, source, notice, published, title, cig, buyer, buyer_key, cpv, place, estimated, price, "
    "framework, offers, winners, ends, ends_from, url"
)
MIN_FOR_DISCOUNT = 3
KEPT = 16
_kept, _lock = OrderedDict(), threading.Lock()


def _where(cpv=(), region=None, months=None, extra=()):
    """Build the conditions that all lists share."""
    parts, values = [], []
    prefixes = [re.sub(r"\D", "", code) for code in cpv]
    if prefixes := [code for code in prefixes if code]:
        parts.append("(" + " OR ".join(["cpv LIKE ?"] * len(prefixes)) + ")")
        values += [f"{code.rstrip('0') or code}%" for code in prefixes]
    if region:
        codes = [code for code, name in NUTS_REGIONS.items() if name == region]
        parts.append("(" + (" OR ".join(["place LIKE ?"] * len(codes)) or "0") + ")")
        values += [f"{code}%" for code in codes]
    if months:
        parts.append("published >= ?")
        values.append(
            (date.fromisoformat(rome_now()[:10]) - timedelta(days=round(months * 30.44))).isoformat()
        )
    for text, value in extra:
        parts.append(text)
        values += value if isinstance(value, list) else [value]
    return (" WHERE " + " AND ".join(parts) if parts else ""), values


def _awards(db, where, values, order="published DESC, notice", limit=None):
    """Read awards that fit the conditions, with region, discount and missing tax codes filled in."""
    create_market(db)
    rows = db.execute(
        f"SELECT {NAMES} FROM awards{where} ORDER BY {order}" + (f" LIMIT {int(limit)}" if limit else ""),
        values,
    )
    names, found = NAMES.split(", "), []
    codes = {buyer_key(name): code for name, code in db.execute("SELECT name, code FROM winner_codes")}
    for row in rows:
        award = dict(zip(names, row, strict=True))
        award["winners"] = json.loads(award["winners"])
        for one in (one for offer in award["winners"] for one in offer["members"]):
            one["code"] = one["code"] or codes.get(buyer_key(one["name"]), "")
        award["framework"] = bool(award["framework"])
        award["discount"] = discount(award)
        award["region"] = NUTS_REGIONS.get(award["place"][:4])
        found.append(award)
    return found


def discount(award):
    """Return how far the price is below the estimate, in percent, or None when they cannot be compared.

    The ceiling of a framework agreement is no price, and an estimate can include options.
    """
    estimated, price = award["estimated"], award["price"]
    if award["framework"] or not estimated or not price or price > estimated:
        return None
    return round(100 * (1 - price / estimated), 1)


def _winner_key(member):
    return member["code"] or buyer_key(member["name"])


def winners(awards):
    """Count by winner. The price of a group is not divided, because the notices do not say how."""
    found = {}
    for award in awards:
        for offer in award["winners"]:
            for one in offer["members"]:
                if one["person"] or not _winner_key(one):
                    continue
                entry = found.setdefault(
                    _winner_key(one),
                    dict(
                        key=_winner_key(one),
                        name=one["name"],
                        wins=0,
                        alone=0,
                        value=0.0,
                        buyers=set(),
                        last="",
                    ),
                )
                entry["wins"] += 1
                if len(offer["members"]) == 1:
                    entry["alone"] += 1
                    entry["value"] += offer["amount"] or 0
                entry["buyers"].add(award["buyer_key"])
                if award["published"] > entry["last"]:
                    entry["last"], entry["name"] = award["published"], one["name"]
    ranked = sorted(found.values(), key=lambda entry: (-entry["wins"], -entry["value"], entry["name"]))
    return [{**entry, "buyers": len(entry["buyers"])} for entry in ranked]


def buyers(awards):
    """Count by buyer, the biggest spender first."""
    found = {}
    for award in awards:
        entry = found.setdefault(
            award["buyer_key"],
            dict(key=award["buyer_key"], name=award["buyer"], awards=0, value=0.0, last=""),
        )
        entry["awards"] += 1
        entry["value"] += award["price"] or 0
        entry["last"] = max(entry["last"], award["published"])
    return sorted(found.values(), key=lambda entry: (-entry["value"], entry["name"]))


def numbers(awards):
    """The few figures above a list."""
    discounts = [award["discount"] for award in awards if award["discount"] is not None]
    return dict(
        awards=len(awards),
        value=sum(award["price"] or 0 for award in awards),
        without_price=sum(award["price"] is None for award in awards),
        discount=median(discounts) if len(discounts) >= MIN_FOR_DISCOUNT else None,
        discounts=len(discounts),
    )


def covered(db):
    """Say which days are saved for each source."""
    create_market(db)
    rows = db.execute("SELECT source, oldest, newest FROM market_read").fetchall()
    return {source: dict(since=oldest, until=newest) for source, oldest, newest in rows}


def overview(db, cpv=(), region=None, months=12, limit=20):
    """Summarize all results that fit. A full year has over 100,000, so an answer is kept until the data changes."""
    create_market(db)
    file = db.execute("PRAGMA database_list").fetchone()[2]
    state = db.execute("SELECT COUNT(*), MAX(rowid) FROM awards").fetchone()
    days = covered(db)
    key = (file, *state, str(days), rome_now()[:10], tuple(cpv), region, months, limit)
    with _lock:
        if key in _kept:
            _kept.move_to_end(key)
            return _kept[key]
    awards = _awards(db, *_where(cpv, region, months))
    found = dict(
        covered=days,
        numbers=numbers(awards),
        winners=winners(awards)[:limit],
        buyers=buyers(awards)[:limit],
        awards=awards[:limit],
    )
    with _lock:
        _kept[key] = found
        while len(_kept) > KEPT:
            _kept.popitem(last=False)
    return found


def history(db, *, buyer=None, winner=None, cpv=(), region=None, months=12, limit=50):
    """List the awards of one buyer or one winner, with their summary."""
    create_market(db)
    extra = [("buyer_key=?", buyer_key(buyer))] if buyer else []
    if winner:
        # The code or a name narrows it down. The exact key is compared below.
        names = [
            row[0] for row in db.execute("SELECT name FROM winner_codes WHERE code=? LIMIT 20", (winner,))
        ]
        if names:
            texts = [winner, *(json.dumps(name, ensure_ascii=False)[1:-1] for name in names)]
            extra.append((" OR ".join(["instr(winners, ?)"] * len(texts)).join("()"), texts))
    awards = _awards(db, *_where(cpv, region, months, extra))
    if winner:
        awards = [
            award
            for award in awards
            if any(_winner_key(one) == winner for offer in award["winners"] for one in offer["members"])
        ]
    years = defaultdict(float)
    for award in awards:
        years[award["published"][:4]] += award["price"] or 0
    return dict(
        covered=covered(db),
        numbers=numbers(awards),
        years=dict(sorted(years.items())),
        winners=winners(awards)[:10],
        buyers=buyers(awards)[:10],
        awards=awards[:limit],
    )


def ending(db, cpv=(), region=None, within=12, limit=100):
    """List contracts that end in the coming months. A buyer often tenders again before that."""
    today = date.fromisoformat(rome_now()[:10])
    until = (today + timedelta(days=round(within * 30.44))).isoformat()
    extra = [("ends >= ?", today.isoformat()), ("ends <= ?", until)]
    return _awards(db, *_where(cpv, region, None, extra), order="ends, notice", limit=limit)


def early_notices(db, cpv=(), region=None, kind=None, limit=100):
    """List market surveys and plans, newest first. Closed ones and older versions are left out."""
    create_market(db)
    extra = [("(deadline IS NULL OR deadline >= ?)", rome_now())]
    if kind:
        extra.append(("kind=?", kind))
    where, values = _where(cpv, region, 6, extra)
    names = "notice, kind, published, deadline, title, buyer, cpv, place, value, documents, url"
    rows = db.execute(
        f"SELECT {names} FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY procedure ORDER BY published DESC) AS place_in "
        f"FROM early_notices) {where} AND place_in=1 ORDER BY published DESC, notice LIMIT {int(limit)}",
        values,
    )
    found = [dict(zip(names.split(", "), row, strict=True)) for row in rows]
    return [{**item, "region": NUTS_REGIONS.get(item["place"][:4])} for item in found]
