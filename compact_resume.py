"""Bounded continuation summary. Full dashboard remains an explicit opt-in."""
import json
from .insights import linked_context_review

# Keep room for transport JSON spacing. Budget applies to this projection, not
# the MCP envelope or host model context window.
TARGET = 700

def _snippet(value, limit=100):
    text = str(value or "")
    return (text[:limit-1] + "…") if len(text)>limit else text

def _size(value):
    return len(json.dumps(value,ensure_ascii=False,separators=(",",":")))

def _items(count):
    return {"count":count,"items":[],"truncated":bool(count)}

def compact_resume(book):
    book=book.trusted_context()
    review_ids, linked = linked_context_review(book)
    warnings={w["task_id"]:w for w in linked["items"]}
    live=book.live
    decisions=[r for r in live if r["type"]=="decision"]
    tasks=sorted((r for r in live if r["type"] in ("task","goal") and r["state"]!="done"),
                 key=lambda r:(r["id"] not in review_ids,r["state"]!="open",
                               r["due"] or float("inf"),-r["ts"]))
    # The full queue belongs to the same authenticated transaction as Book.
    pending=book.pending_conflicts()
    pending_count=int(pending["count"])
    if pending_count:
        action="Confirm: keep the existing decision or replace it with the new proposal."
    elif review_ids:
        action="Confirm the changed linked context before proceeding: "+next((r["text"] for r in tasks if r["id"] in review_ids),"review linked task")
    else:
        checkpoint=next((r for r in live if r["type"]=="checkpoint" and r["next_step"]),None)
        first_open=next((r for r in tasks if r["state"]=="open"),None)
        if checkpoint:
            action=checkpoint["next_step"]
        elif first_open:
            action=first_open["next_step"] or first_open["text"]
        elif tasks:
            action="Review blocked task: "+tasks[0]["text"]
        else:
            action=None
    result={"active_decisions":_items(len(decisions)),"pending_tasks":_items(len(tasks)),
            "pending_conflicts":_items(pending_count),"next_step":_snippet(action,160) if action else None}

    def row(r,task=False):
        out={"id":r["id"],"version":r["version"],"text":_snippet(r["text"],80)}
        if len(r["text"])>80:out["text_truncated"]=True
        if task:
            out.update(state=r["state"],progress=r["progress"])
            if r["due"]:out["due"]=r["due"]
            if r["id"] in review_ids:
                out["clarification_required"]=True
                w=warnings.get(r["id"])
                if w:
                    out["linked_change"]={k:w[k] for k in ("previous_id","previous_version","current_id","current_version")}
            elif r["next_step"]:
                out["next_step"]=_snippet(r["next_step"],70)
        return out

    def conflict_row(r):
        # Keep only the source IDs needed for explicit review, never silently
        # turn a rejected write into a confirmed memory.
        out={k:r[k] for k in ("id","existing_id","current_id","current_version") if k in r}
        out["conflicting_text"]=_snippet(r.get("conflicting_text",""),70)
        if r.get("stale_target"):out["stale_target"]=True
        if r.get("text_truncated") or len(r.get("conflicting_text",""))>70:out["text_truncated"]=True
        return out

    # First surface actionable conflicts and stale linked tasks. If there is
    # not room for every item, counts and truncation explicitly require full
    # mode; do not invent missing items or drop the clarification warning.
    groups=[("pending_conflicts",[conflict_row(r) for r in pending["items"]]),
            ("pending_tasks",[row(r,True) for r in tasks]),
            ("active_decisions",[row(r) for r in decisions])]
    for key,rows in groups:
        group=result[key]
        for r in rows:
            group["items"].append(r)
            if _size(result)>TARGET:
                group["items"].pop()
                break
        group["truncated"]=len(group["items"])<group["count"]
    return result
