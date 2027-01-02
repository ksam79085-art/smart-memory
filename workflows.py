"""Smart Brain workflows. Audit metadata is bounded, local to this process and content-free."""
from collections import OrderedDict, deque, Counter
from functools import wraps
import inspect
from statistics import mean
from math import ceil
from threading import Lock
from time import time,perf_counter
from typing import Annotated,Literal
from pydantic import Field
from mcp.server.auth.middleware.auth_context import get_access_token
from . import review as r
from .intelligence import ID
from .read_profile import PROFILE


class Outcome(r.Input):
    correct: bool | None = None
    completed: bool
    cost: r.Price | None = None


NS=Annotated[str,Field(min_length=1,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")]
Labels=Annotated[list[r.Label],Field(max_length=16)]
Tokens=Annotated[int,Field(ge=0,le=100000000)]
Selection=Annotated[list[Annotated[int,Field(ge=0,le=12000)]],Field(min_length=1,max_length=8)]

class Metrics:
    def __init__(self):
        self.started_at = int(time())
        self.rows=OrderedDict()
        self.lock=Lock()

    @staticmethod
    def identity():
        a=get_access_token()
        return (a.subject,a.client_id) if a and a.subject else None

    def add(self,owner,item):
        with self.lock:
            buf=self.rows.setdefault(owner,deque(maxlen=100))
            buf.append(item)
            self.rows.move_to_end(owner)
            if len(self.rows)>128: self.rows.popitem(last=False)

    def record(self,owner,item):
        trace=PROFILE.get()
        if trace is not None:
            # Dispatch context follows AnyIO into its worker thread. The SDK
            # boundary records this row after output conversion completes.
            trace.row=(self,owner,item)
        else:
            self.add(owner,item)

    def capture(self,fn):
        if inspect.iscoroutinefunction(fn):
            @wraps(fn)
            async def async_wrapper(*args,**kwargs):
                owner=self.identity()
                start=perf_counter()
                trace=PROFILE.get()
                if trace is not None:
                    trace.handler_enter=start
                status="error"
                try:
                    out=await fn(*args,**kwargs)
                    status="ok"
                    return out
                finally:
                    if owner and fn.__name__!="performance_report":
                        item={"tool":fn.__name__,"time":int(time()),"status":status,
                              "ms":round((perf_counter()-start)*1000,2),
                              "change":None,"check_counts":None}
                        self.record(owner,item)
            return async_wrapper

        @wraps(fn)
        def wrapper(*args,**kwargs):
            owner=self.identity()
            start=perf_counter()
            trace=PROFILE.get()
            if trace is not None:
                trace.handler_enter=start
            status="error"
            changes=None
            checks=None
            try:
                out=fn(*args,**kwargs)
                status="ok"
                if isinstance(out,dict):
                    if fn.__name__=="proof_of_work":
                        checks=dict(Counter(v["status"] for v in out["checks"]))
                    if out.get("result") in ("conflict","expired"): status=out["result"]
                    if out.get("preview") is True: changes="preview"
                    if out.get("deleted") is False: status="not_found"
                    if "result" in out: changes=out["result"]
                    if "deleted" in out: changes="deleted" if out["deleted"] else "unchanged"
                    if "records" in out and fn.__name__=="chat_import":
                        changes=sum(v["result"]=="saved" for v in out["records"])
                return out
            finally:
                if owner and fn.__name__!="performance_report":
                    item={"tool":fn.__name__,"time":int(time()),"status":status,
                          "ms":round((perf_counter()-start)*1000,2),"change":changes,"check_counts":checks}
                    self.record(owner,item)
        return wrapper

    def report(self):
        with self.lock:
            rows=list(self.rows.get(self.identity(),[]))
        checks=Counter()
        for item in rows:
            checks.update(item["check_counts"] or {})
        def latency(sample):
            values = sorted(x["ms"] for x in sample)
            def percentile(p):
                return values[ceil(len(values)*p)-1] if values else None
            return {"p50":percentile(.50), "p95":percentile(.95), "max":percentile(1)}

        by_tool = {}
        for name in sorted({x["tool"] for x in rows}):
            group = [x for x in rows if x["tool"] == name]
            phase_names=sorted({k for x in group for k in x.get("timings_ms",{})})
            phase_means={k:round(mean(x["timings_ms"][k] for x in group
                                      if k in x.get("timings_ms",{})),3) for k in phase_names}
            by_tool[name] = {"sample":len(group), "handler_ms":latency(group),
                             "statuses":dict(Counter(x["status"] for x in group)),
                             "mean_phase_ms":phase_means,
                             "read_cache":dict(Counter(x["read_cache"] for x in group
                                                       if x.get("read_cache")))}
        return {"backend_version":"1.10.0","handler_ms":latency(rows), "per_tool":by_tool, "tracking_started":self.started_at,
                "oldest_sample_time":rows[0]["time"] if rows else None,
                "distinct_tools":len(by_tool),"proof_counts":dict(checks),"sample":len(rows),"status_counts":dict(Counter(x["status"] for x in rows)),
                "mean_handler_ms":round(mean(x["ms"] for x in rows),2) if rows else None,
                "by_tool":dict(Counter(x["tool"] for x in rows)),"recent":rows[::-1][:20],
                "timings_basis":"Content-free local measurements. Admission/snapshot I/O include transport and DB work; sqlite_select_ms measures Search/Book SELECT materialization. SDK output conversion is measured, not final HTTP encoding or host/network wait. Phase timings can overlap; do not sum them.",
                "coverage":"Up to 100 handler calls for current account and client across spaces since process restart. Excludes performance_report, validation, auth and transport errors. Nearest-rank percentiles. Handler success does not measure accuracy."}

def register(tool,principal,book,metrics,anno,security):
    read={"annotations":anno(read=True),"meta":security("memory:read")}
    write={"annotations":anno(),"meta":security("memory:read","memory:write")}

    @tool(**read)
    def review_evidence(items:Annotated[list[r.Evidence],Field(min_length=1,max_length=12)])->dict:
        """Aggregate cited support, disagreement and missing evidence after host source review."""
        principal()
        return r.evidence(items)

    @tool(**read)
    def proof_of_work(items:Annotated[list[r.Check],Field(min_length=1,max_length=15)])->dict:
        """Check expected versus observed tool results. Include artifact or run references. Never invent observations."""
        principal()
        return r.proof(items)

    @tool(**read)
    def prompt_review(goal:r.Text,context:r.Text|None=None,output:r.Text|None=None,constraints:r.Text|None=None,criteria:r.Text|None=None)->dict:
        """Organize a request and identify missing intent, limits and success criteria."""
        principal()
        return r.prompt(goal,context,output,constraints,criteria)

    @tool(**read)
    def answer_review(body:r.Excerpt,required:Labels|None=None,perspectives:Labels|None=None)->dict:
        """Flag missing phrases, sweeping language, missing viewpoint terms and standalone arithmetic errors. Report unchecked equations separately."""
        principal()
        return r.review(body,required or [],perspectives or [])

    @tool(**read)
    def compare_answers(options:Annotated[list[r.Option],Field(min_length=2,max_length=6)],
                        required:Labels,input_tokens:Tokens,output_tokens:Tokens,budget:r.Price|None=None)->dict:
        """Compare supplied answers and estimate cost from provided prices in a single currency."""
        principal()
        return r.compare(options,required,input_tokens,output_tokens,budget)

    @tool(**read)
    def what_if(scenarios:Annotated[list[r.Scenario],Field(min_length=1,max_length=12)])->dict:
        """Compute revenue, net, margins, changes from the first scenario and break-even units."""
        principal()
        return r.simulate(scenarios)

    @tool(**read)
    def document_check(fields:Annotated[list[r.FieldValue],Field(min_length=1,max_length=100)],required:Labels|None=None)->dict:
        """Compare fields extracted by the host from PDFs, spreadsheets or notes, preserving page or cell references."""
        principal()
        return r.reconcile(fields,required or [])

    @tool(**read)
    def privacy_scan(body:r.Excerpt)->dict:
        """Redact labelled names and common identifiers in approved text before onward sharing. Never submit credentials here."""
        principal()
        return r.redact(body)

    @tool(**read)
    def chat_preview(raw:r.Excerpt)->dict:
        """Preview a selected chat excerpt without saving. Accept JSON messages, a single conversation or lines."""
        principal()
        return r.chat_summary(r.parse_safe(raw))

    @tool(**write)
    def chat_import(ns:NS,raw:r.Excerpt,selected:Selection,source:r.Label,approved:bool,
                    preview_id:Annotated[str,Field(pattern=r"^[a-f0-9]{64}$")]|None=None)->dict:
        """Pass preview_id from chat_preview to detect changes. Import only specifically approved redacted indices."""
        if not approved: raise ValueError("Review selected messages and obtain consent")
        with book(ns,"memory:write") as b:
            return r.import_chat(b,raw,selected,source,preview_id)

    @tool(**read)
    def project_run(ns:NS,steps:Annotated[list[Literal["profile","alerts","resume","review"]],Field(min_length=1,max_length=4)],
                    horizon_days:Annotated[int,Field(ge=0,le=365)]=7)->dict:
        """Execute selected read-only routines in one space. No background work or external writes."""
        with book(ns) as b: return r.plan_run(b,steps,horizon_days)

    @tool(**read)
    def performance_report(outcomes:Annotated[list[Outcome],Field(max_length=100)]|None=None)->dict:
        """Report real handler timings and counts. Optional separately labelled, caller-rated task outcomes in one currency."""
        principal()
        result=metrics.report()
        if outcomes:
            rated=[o.correct for o in outcomes if o.correct is not None]
            costs=[o.cost for o in outcomes if o.cost is not None]
            result["supplied_sample"]={"tasks":len(outcomes),"completed":sum(o.completed for o in outcomes),
                "unrated":len(outcomes)-len(rated),"rated":len(rated),"correct":sum(rated),"accuracy":mean(rated) if rated else None,
                "priced":len(costs),"known_cost":round(sum(costs),10) if costs else None}
        return result

    @tool(annotations=anno(destructive=True),meta=security("memory:read","memory:write"))
    def undo_change(ns:NS,id:ID,preview:bool=False)->dict:
        """Use preview=true to inspect fields before restoring the parent of an active ID. Cannot undo deletion."""
        with book(ns,"memory:write") as b:
            current=b.rows.get(id)
            if not current or not current["prev_id"]: raise ValueError("No prior version")
            if current["status"] != "active":
                raise ValueError("Stale version")
            if preview:
                return b.restore_preview(id, current["prev_id"])
            return b.change(id,None,None,restore=current["prev_id"])

    @tool(annotations=anno(destructive=True),meta=security("memory:read","memory:write"))
    def preference_feedback(ns:NS,topic:r.Label,preference:r.Text,approved:bool,previous:ID|None=None,
                            expires:Annotated[int,Field(ge=1,le=253402300799)]|None=None)->dict:
        """Save an approved preference with optional Unix expiry, or revise it using the active ID."""
        from .intelligence import norm, Details
        key="style."+norm(topic)
        if not approved or len(key)>96 or not norm(topic): raise ValueError("Specify approved short topic")
        if r.redact(topic+" "+preference)["detected"]: raise ValueError("Remove identifiers before saving")
        with book(ns,"memory:write") as b:
            if previous:
                row=b.rows.get(previous)
                if not row or row["key"]!=key or row["type"]!="rule": raise ValueError("Different preference")
                patch = {"expires":expires} if expires is not None else {}
                return b.change(previous,preference,Details(source="explicit feedback",**patch))
            return b.save(preference,"rule",Details(key=key,source="explicit feedback",expires=expires))

    @tool(**read)
    def undo_preview(target:r.Label,before:r.Text,after:r.Text,current:r.Text)->dict:
        """Plan a reversible text edit on a host resource only if the current snapshot still matches. No external write."""
        principal()
        if before==after: return {"status":"unchanged", "executed":False}
        if current==before: return {"status":"already_restored","executed":False}
        if current!=after: return {"status":"blocked_diverged","executed":False}
        return {"target":target,"executed":False, "length_change":len(before)-len(after),
                "status":"review_required","replacement":before,
                "execute":"Confirm target and exact change, verify revision again, then use authorized host editor."}
