"""What a bid still needs, and what does not fit together, shortly before it is sent.

Every line names the page or the official notice it comes from. "satisfied" means that our data or a
person says so. It never means that a bid may be sent: a person has to read the documents for that.
"""

import threading
from collections import OrderedDict

from tender_ai.database.notices import rome_now
from tender_ai.extraction.checklist import build_checklist
from tender_ai.extraction.key_facts import buyer_pages
from tender_ai.extraction.requirements import pages_key
from tender_ai.matching.requirement_checks import CHECKS, date_value, fill, text_value
from tender_ai.services.findings import is_conflict

WARNING = (
    "This is not a confirmation that the bid is complete or may be sent. A person must read the documents, "
    "and check every deadline, amount and requirement, before bidding."
)
TEXTS = {
    # Lines of the list.
    "deadline_open": "The offer must arrive by {0}",
    "deadline_past": "The deadline was {0}",
    "deadline_conflict": "The documents and the official notice give different deadlines. Work to the earlier one",
    "deadline_none": "No deadline is known. Look for it in the documents",
    "ticked": "Ticked off on {0} in your checklist",
    "ticked_by": "Ticked off on {0} by {1} in your checklist",
    "to_prepare": "Asked for. Not ticked off in your checklist",
    "sometimes": "Asked for in some cases only. Read when it applies to you",
    "unsure": "Named in the documents. Read if you must hand it in",
    "both": "Some pages ask for it and others do not. Read each one",
    "no_company": "Choose a company to compare this with its data",
    "award": "Write the offer with this in mind",
    "guarantee": "Read the amount and the form it needs. Not ticked off in your checklist",
    # Things that do not fit together.
    "no_documents": "No buyer documents are saved, so this list cannot know what they ask",
    "unread": "{0} documents are not read yet, so things can be missing here",
    "facts_differ": "{0}: the documents and the official notice do not agree",
    "other_value": "{0}: the documents give more than one",
    "lot_differs": "Lot {0}: the documents give different values",
    "award_differs": "{0}: the pages differ, or it depends on the lot",
    "expired": "{0} ended on {1}",
    "ends_early": "{0} ends on {1}, before the deadline",
    "no_file": "{0} counts for a requirement, but no file is named as proof",
    "ticked_but": "“{0}” is ticked off, but your company data does not show it",
    "late_task": "“{0}” is planned for {1}, after the deadline",
    "not_verified": "{0} values were found automatically and no person has checked them",
    "outdated": "{0} checked values are no longer in the documents. The buyer may have changed them",
    "marked_wrong": "{0} was marked as wrong. Find the right value",
}
# The step of the bid checklist that belongs to a document. Others get a task of their own.
STEPS = {
    "European Single Procurement Document": "step:dgue",
    "Technical proposal": "step:technical",
    "Price proposal": "step:price",
    "ANAC payment receipt": "step:fee",
    "Bid guarantee": "step:guarantee",
    "Site visit": "step:visit",
}
TOPICS = ("documents", "guarantee", "visit")
# How sure it is that a document is asked for, the surest first.
STRONG = ("required", "conditional", "optional", "review")
# From the comparison with a company to the words of this list.
STATUS = {"pass": "satisfied", "fail": "missing", "review": "review", "unknown": "review"}
# Without this company data there is no proof yet.
NO_PROOF = ("No certificates are", "No past contracts are", "No yearly turnover is")
KEPT = 16
_lists, _lock = OrderedDict(), threading.Lock()


def asked_documents(pages):
    """List the documents, the guarantee and the visit that the buyer asks for, one line for each."""
    pages = buyer_pages(pages)
    key = pages_key(pages)
    with _lock:
        if key in _lists:
            _lists.move_to_end(key)
            return _lists[key]
    files = {}
    for path, number, text in pages:
        page = dict(number=number, text=str(text), method="saved", review=False)
        files.setdefault(str(path), dict(path=str(path), pages=[]))["pages"].append(page)
    groups = build_checklist(list(files.values()))
    found = []
    for topic in TOPICS:
        by_title = {}
        for item in groups[topic]:
            if item["title"] != "Additional document":
                by_title.setdefault(item["title"], []).append(item)
        for items in by_title.values():
            wanted = [item for item in items if item["status"] in STRONG]
            if not wanted:
                continue  # The documents say that it is not needed.
            best = min(wanted, key=lambda item: (STRONG.index(item["status"]), not item["detail"]))
            conflict = any(item.get("conflict") for item in items)
            found.append({**best, "topic": topic, "status": "both" if conflict else best["status"]})
    with _lock:
        _lists[key] = found
        while len(_lists) > KEPT:
            _lists.popitem(last=False)
    return found


def _count(number):
    return text_value(number)


def _problem(text, values=(), place=None, notice=None, key="", section=""):
    """Describe something that does not fit together."""
    values = list(values)
    return dict(
        text=TEXTS[text],
        values=values,
        detail=fill(TEXTS[text], values),
        source=_cite(place),
        notice_url=notice,
        key=key,
        section=section,
    )


def _cite(place):
    if not place or not place.get("document"):
        return None
    return {name: place[name] for name in ("source", "document", "page", "excerpt")}


def _ticked(task):
    day = date_value(task["done_at"][:10])
    if task["done_by"]:
        return "ticked_by", [day, text_value(task["done_by"])]
    return "ticked", [day]


def readiness(tender, place, checks=None):
    """Put together what is still open for one tender.

    ``tender`` holds what the page of the tender shows: found (from findings()), deadline_at, notice_url,
    guarantee, tasks, documents and unread. ``place`` names a source for the reader. ``checks`` are the
    rules compared with a company, or None when none was chosen.
    """
    found, tasks = tender["found"], {task["key"]: task for task in tender["tasks"] if task["key"]}
    items = []

    def add(group, title, status, text, values=(), source=None, notice=None, **more):
        values = list(values)
        items.append(
            dict(
                group=group,
                title=title,
                asks=more.get("asks", ""),
                status=status,
                text=text,
                values=values,
                detail=fill(text, values),
                source=_cite(source),
                notice_url=notice,
                key=more.get("key", ""),
                records=more.get("records", []),
                task=more.get("task"),
            )
        )

    facts = {fact["kind"]: fact for fact in found["facts"]}
    _deadline(add, facts.get("deadline"), tender)
    _documents(add, tender, tasks, place)
    _requirements(add, found, checks, tasks)
    for item in found["award"]:
        if not _wrong(item):
            add(
                "award",
                item["title"],
                "review",
                TEXTS["award"],
                source=item,
                asks=item["detail"],
                key=item["key"],
            )
    return dict(
        warning=WARNING,
        items=items,
        counts={
            name: sum(item["status"] == name for item in items) for name in ("satisfied", "missing", "review")
        },
        problems=_problems(tender, checks, tasks),
    )


def _wrong(entry):
    return bool(entry["check"]) and entry["check"]["result"] == "wrong"


def _deadline(add, fact, tender):
    """Add the line about the deadline. It is only satisfied when notice and documents agree."""
    day, place = tender["deadline_at"], fact if fact and fact.get("key") else None
    notice = tender["notice_url"]
    title = "Deadline for offers"
    if place and is_conflict(fact):
        add(
            "deadline",
            title,
            "review",
            TEXTS["deadline_conflict"],
            source=place,
            notice=notice,
            key=fact["key"],
        )
    elif day or place:
        day = day or fact["detail"]
        late = day < rome_now()[: len(day)]
        text = TEXTS["deadline_past" if late else "deadline_open"]
        # A date that only the documents have, or that a program read, still needs a person.
        sure = tender["deadline_at"] and not late
        status = "missing" if late else "satisfied" if sure else "review"
        source = dict(source=place, notice=notice if tender["deadline_at"] else None)
        add("deadline", title, status, text, [date_value(day)], key=fact["key"] if place else "", **source)
    elif notice:
        add("deadline", title, "missing", TEXTS["deadline_none"], notice=notice)


def _documents(add, tender, tasks, place):
    """Add a line for each document to hand in. A task that is ticked off in the checklist settles it."""
    guarantee = False
    for item in asked_documents(tender["found"]["pages"]):
        title = item["title"]
        guarantee = guarantee or item["topic"] == "guarantee"
        key = STEPS.get(title) or f"doc:{title}"
        task = tasks.get(key)
        if task and task["done_at"]:
            name, values = _ticked(task)
            status, text = "satisfied", TEXTS[name]
        else:
            values = []
            status, text = {
                "required": ("missing", TEXTS["guarantee" if item["topic"] == "guarantee" else "to_prepare"]),
                "conditional": ("review", TEXTS["sometimes"]),
                "optional": ("review", TEXTS["sometimes"]),
                "both": ("review", TEXTS["both"]),
            }.get(item["status"], ("review", TEXTS["unsure"]))
        source = place(dict(source=item["source"], page=item["page"], excerpt=item["evidence"]))
        add(
            "documents",
            title,
            status,
            text,
            values,
            source=source,
            asks=item["detail"],
            task=_task(task, key),
        )
    if tender["guarantee"] and not guarantee:
        task = tasks.get("step:guarantee")
        done = task and task["done_at"]
        name, values = _ticked(task) if done else ("guarantee", [])
        add(
            "documents",
            "Bid guarantee",
            "satisfied" if done else "missing",
            TEXTS[name],
            values,
            notice=tender["notice_url"],
            asks=" ".join(tender["guarantee"])[:300],
            task=_task(task, "step:guarantee"),
        )


def _task(task, key):
    return dict(key=key, id=task["id"] if task else None, done=bool(task and task["done_at"]))


def _requirements(add, found, checks, tasks):
    """Add a line for each rule about who can bid, with what the company data says."""
    by_key = {check["key"]: check for check in checks or []}
    seen = set()
    for rule in found["rules"]:
        same = (rule["kind"], rule["title"], rule["detail"])
        if rule["kind"] not in CHECKS or _wrong(rule) or same in seen:
            continue
        seen.add(same)
        check, task = by_key.get(rule["key"]), tasks.get(rule["key"])
        values, records = [], []
        if check:
            status, text, values, records = (
                STATUS[check["status"]],
                check["text"],
                check["values"],
                check["records"],
            )
            if check["text"].startswith(NO_PROOF):
                status = "missing"
            if check["optional"] and status == "missing":
                status = "review"
        else:
            status, text = "review", TEXTS["no_company"]
        # A person can tick off what the company data does not hold, but not what it contradicts.
        open_question = not check or check["status"] == "unknown" or (status == "review" and not records)
        if open_question and task and task["done_at"]:
            name, values = _ticked(task)
            status, text = "satisfied", TEXTS[name]
        more = dict(asks=rule["detail"], key=rule["key"], records=records, task=_task(task, rule["key"]))
        add("requirements", rule["title"], status, text, values, source=rule, **more)


def _problems(tender, checks, tasks):
    """Collect what does not fit together: missing files, conflicts, company data, tasks, and unchecked values."""
    found, notice, problems = tender["found"], tender["notice_url"], []
    entries = [entry for entry in (*found["facts"], *found["rules"], *found["award"]) if entry["key"]]
    if not tender["documents"]:
        problems.append(_problem("no_documents", notice=notice, section="files"))
    elif tender["unread"]:
        problems.append(_problem("unread", [_count(tender["unread"])], section="files"))
    for fact in found["facts"]:
        title = [text_value(fact["title"])]
        if is_conflict(fact):
            problems.append(_problem("facts_differ", title, fact, notice, fact["key"]))
        if fact.get("others") and not (fact["check"] and fact["check"]["result"] != "wrong"):
            problems.append(_problem("other_value", title, fact["others"][0], key=fact["key"]))
    for lot in found["lots"]:
        if lot["unclear"]:
            place = (lot["amounts"] or lot["deadlines"])[-1]
            problems.append(_problem("lot_differs", [text_value(lot["lot"])], place))
    for title in dict.fromkeys(
        item["title"] for item in found["award"] if item["unclear"] and not item["check"]
    ):
        item = next(item for item in found["award"] if item["title"] == title)
        problems.append(_problem("award_differs", [text_value(title)], item, key=item["key"]))
    problems += _company_problems(tender, checks or [], tasks)
    for entry in entries:
        if _wrong(entry):
            problems.append(_problem("marked_wrong", [text_value(entry["title"])], entry, key=entry["key"]))
    day = (tender["deadline_at"] or "")[:10]
    for task in tender["tasks"]:
        if day and not task["done_at"] and (task["due"] or "") > day:
            values = [text_value(task["title"]), date_value(task["due"])]
            problems.append(_problem("late_task", values, notice=notice))
    open_entries = {entry["key"]: entry for entry in entries if not entry["check"]}
    if open_entries:
        first = next(iter(open_entries.values()))
        problems.append(
            _problem(
                "not_verified", [_count(len(open_entries))], first, key=first["key"], section="requirements"
            )
        )
    if found["outdated"]:
        problems.append(_problem("outdated", [_count(len(found["outdated"]))], section="requirements"))
    return problems


def _company_problems(tender, checks, tasks):
    """Collect what is wrong with the company records that the rules were compared with."""
    problems, seen = [], set()
    deadline = (tender["deadline_at"] or "")[:10]
    today = rome_now()[:10]
    for check in checks:
        for record in check["records"]:
            if record["type"] == "turnover" or (record["type"], record["name"]) in seen:
                continue
            seen.add((record["type"], record["name"]))
            name = text_value(record["name"])
            until = record["until"] if record["type"] == "certificate" else ""
            if until and until < today:
                problems.append(_problem("expired", [name, date_value(until)], check, key=check["key"]))
            elif until and until < deadline:
                problems.append(_problem("ends_early", [name, date_value(until)], check, key=check["key"]))
            elif check["status"] == "pass" and not record["file"]:
                problems.append(_problem("no_file", [name], check, key=check["key"]))
        task = tasks.get(check["key"])
        if check["status"] == "fail" and task and task["done_at"]:
            problems.append(_problem("ticked_but", [text_value(task["title"])], check, key=check["key"]))
    return problems
