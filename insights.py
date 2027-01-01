"""Read-only projections within an already authenticated, single-space transaction."""
import re
from collections import Counter
from datetime import datetime, timezone
from . import intelligence as mem


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="milliseconds")


def event(b, row, full=False):
    prev = b.rows.get(row["prev_id"])
    change = event_kind(row)
    info = dict(id=row["id"], root_id=b.roots[row["id"]], type=row["type"], version=row["version"],
                event=change, at=iso(row["ts"]), status=row["status"],
                changed_fields=mem.field_changes(row, prev) if prev else [],
                expired=bool(row["expires"] and row["expires"] <= mem.now()))
    if full:
        info.update(row)
    elif not info["expired"] and row["status"] == "active":
        info["title"] = row["text"][:120]
    return info


def history(b, mid, kind, since, until, offset, limit, expected):
    if since is not None and until is not None and since >= until:
        raise ValueError("Use a start time before the exclusive end")
    rows = [r for r in (b.history(mid) if mid else b.rows.values())
            if (not kind or r["type"] == kind)
            and (since is None or r["ts"] >= since*1000)
            and (until is None or r["ts"] < until*1000)]
    rev = mem.snapshot(rows)
    if expected and rev != expected:
        raise ValueError("Timeline changed. Start again at offset zero")
    page = rows[offset:offset+limit]
    return {"history":[event(b, r, full=True) for r in page], "total":len(rows),
            "scope":"record" if mid else "space", "snapshot":rev,
            "next_offset":offset+limit if offset+limit < len(rows) else None,
            "order":"newest first, UTC", "events":dict(Counter(event_kind(r) for r in rows))}


def event_kind(r):
    return "restored" if r.get("restored_from") else "updated" if r["prev_id"] else "created"


# Conservative signals, not semantic truth judgements. Restrict to short claims.
PAIR = re.compile(r"^(.{1,80}?)(?:\s*[:=]\s*|\s+(?:is|was|hai|है)\s+)(.{1,160})$")
NEGATION = re.compile(r"^(.{1,80}?)\s+(?:does not|doesn't|did not|didn't|do not|don't|never)\s+(.{1,100})$")
GROUPS = {"colour":"color","रंग":"color","rang":"color","budget":"budget","बजट":"budget",
          "deadline":"due date","due date":"due date","नियत तारीख":"due date"}


def claims(r):
    if r["type"] not in ("fact","rule","assumption","decision"):
        return
    text = mem.norm(r["text"]).rstrip(".।")
    if not text or len(text)>240:
        return
    pair = PAIR.fullmatch(text)
    if pair:
        subject, value = pair.groups()
        if subject.startswith(("http","https")) or not any(c.isalpha() for c in subject):
            return
    else:
        subject, value = "", text
    value = re.sub(r"(?<=\d),(?=\d{2,3}(?:,|\D|$))", "", value)
    labels = [subject,r["key"],*r["aliases"]]
    for label in dict.fromkeys(labels):
        key = mem.norm(label).replace("_"," ").replace("."," ").strip()
        if key and len(key)<=96:
            yield ("value",GROUPS.get(key,key)),value
    neg = NEGATION.fullmatch(text)
    if neg:
        yield ("polarity", " ".join(neg.groups())), False
    elif not pair:
        yield ("polarity", text), True


def conflicts(rows, focus_id=None):
    first, pairs, issues = {}, set(), []
    for row in rows:
        for signal, value in claims(row):
            previous, other = first.setdefault(signal,(row,value))
            if previous["id"]==row["id"] or value==other:
                continue
            ids=(previous["id"],row["id"])
            if focus_id and focus_id not in ids:
                continue
            if ids in pairs:
                continue
            pairs.add(ids)
            issues.append({"signal":signal[0], "subject":signal[1], "ids":list(ids),
                           "statements":[previous["text"][:240],row["text"][:240]],
                           "unconfirmed":"assumption" in (previous["type"],row["type"])})
    return {"count":len(issues),"items":issues[:10],"truncated":len(issues)>10,
            "basis":"Possible differences in labels, aliases or negation. Check sources before changing a record."}


def linked_context_review(b):
    """Conservative, read-only stale-dependency signal for unfinished task/goal links.

    Compare the exact linked version at the last relevant task edit to the current
    live version. Only flag a removed whole token still referenced by the task
    when a replacement token is absent. This is a review signal, not semantic truth
    or a persisted blocker, and never authorizes changing a task or its source.
    """
    order = {i:n for n,i in enumerate(b.rows)}
    current = {b.roots[r["id"]]:r for r in b.live}
    chains = {}
    for row in b.rows.values():
        chains.setdefault(b.roots[row["id"]], []).append(row)
    affected, issues = set(), []
    for task in b.live:
        if task["type"] not in ("task","goal") or task["state"] == "done" or not task["links"]:
            continue
        # A due-date/state/progress edit does not reconfirm the task wording.
        anchor = task
        while anchor["prev_id"]:
            prior = b.rows[anchor["prev_id"]]
            if any(prior[k] != anchor[k] for k in ("text","next_step","links","type")):
                break
            anchor = prior
        words = mem.terms(task["text"]+" "+task["next_step"])
        for root in task["links"]:
            active = current.get(root)
            if not active or active["type"] not in ("fact","decision","assumption"):
                continue
            if order[active["id"]] >= order[anchor["id"]]:
                continue
            previous = next((r for r in chains[root] if order[r["id"]] >= order[anchor["id"]]),None)
            if not previous or previous["type"] != active["type"]:
                continue
            old_words,new_words = mem.terms(previous["text"]),mem.terms(active["text"])
            removed = {w for w in old_words-new_words if len(w)>=3 or w.isdigit()}
            added = {w for w in new_words-old_words if len(w)>=3 or w.isdigit()}
            if not added or not (removed & words) or added & words:
                continue
            affected.add(task["id"])
            if len(issues)<25:
                issues.append({"task_id":task["id"],"task_version":task["version"],
                     "linked_root_id":root,"previous_id":previous["id"],"previous_version":previous["version"],
                     "current_id":active["id"],"current_version":active["version"],
                     "signal":"possible_stale_dependency","clarification_required":True})
            break
    return affected, {"count":len(affected),"items":issues,"truncated":len(affected)>len(issues),
                      "basis":"A linked value changed after task wording was set; task still references an old term. Confirm the intended task value; different values may be intentional. No stored state changed."}


def brief(b, overview, linked_review_ids=None):
    current = b.live
    total = overview["task_summary"]["total"]
    tasks = [r for r in current if r["type"] in ("task","goal")]
    tasks.sort(key=lambda r:(r["due"] or float("inf"),-r["ts"]))
    opened = [r for r in tasks if r["state"]=="open"]
    blocked = [r for r in tasks if r["state"]=="blocked"]
    checkpoint = next(iter(overview["latest_checkpoint"]),None)
    linked_review_ids = linked_review_ids or set()
    ready = [r for r in opened if r["id"] not in linked_review_ids]
    review_focus = next((r for r in opened if r["id"] in linked_review_ids),None)
    focus = checkpoint if checkpoint and checkpoint["next_step"] else next(iter(ready),None)
    today = mem.now()
    def item(row):
        return {k:row[k] for k in ("id","text","state","due","progress","next_step","type")}
    score = round(sum(r["progress"] for r in tasks)/total,1) if total else None
    result = {"namespace":b.ns,"as_of":today, "active":len(current),
              "by_type":dict(Counter(r["type"] for r in current)),
              "expired":len(b.active)-len(current),"superseded":len(b.rows)-len(b.active),
              "average_task_progress":score,"open":len(opened),
              "due_next_week":sum(bool(r["due"] and today<=r["due"]<=today+604800)
                                  for r in opened+blocked),
              "recent":[event(b,r) for r in list(b.rows.values())[:20]],
              "inventory":[{"id":r["id"],"kind":r["type"],"title":r["text"][:120],
                            "at":iso(r["ts"]), "version":r["version"]} for r in current[:30]],
              "blockers":[item(r) for r in blocked[:8]],
              "ready":[item(r) for r in ready[:8]],"review":conflicts(current),
              "linked_context_review":overview.get("linked_context_review",{"count":0,"items":[],"truncated":False}),
              "focus":({"id":focus["id"],"action":focus["next_step"] or focus["text"],
                        "basis":"checkpoint" if focus is checkpoint else "next open task"}
                       if focus else {"id":review_focus["id"],"action":"Confirm the changed linked context before proceeding: "+review_focus["text"],
                                      "basis":"linked context review"} if review_focus else None)}
    return result
