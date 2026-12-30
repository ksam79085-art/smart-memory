"""Offline analysis of bounded, explicitly supplied inputs. No network calls."""
import json
import re
import math
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from collections import Counter
from pydantic import BaseModel, ConfigDict, Field
from .intelligence import norm, Details

Label = Annotated[str, Field(min_length=1,max_length=160)]
Text = Annotated[str, Field(min_length=1,max_length=2000)]
Excerpt = Annotated[str, Field(min_length=1,max_length=12000)]
Number = Annotated[float, Field(ge=-1e12,le=1e12,allow_inf_nan=False)]
Price = Annotated[float, Field(ge=0,le=1e9,allow_inf_nan=False)]

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True,allow_inf_nan=False)

class Evidence(Input):
    claim: Text
    source: Label | None = None
    excerpt: Text | None = None
    relation: Literal["supports","contradicts","unclear"]="unclear"

class Check(Input):
    requirement: Label
    expected: Text
    observed: Text | None = None
    artifact: Label | None = None

class Option(Input):
    name: Label
    answer: Text
    input_per_million: Price | None = None
    output_per_million: Price | None = None
    fixed_cost: Price = 0

class Scenario(Input):
    name: Label
    units: Number
    value_per_unit: Number
    cost_per_unit: Price
    overhead: Price = 0

class FieldValue(Input):
    document: Label
    location: Label
    key: Label
    value: Text

def evidence(items):
    groups={}
    for x in items:
        g=groups.setdefault(norm(x.claim),{"claim":x.claim,"sources":[]})
        if x.source and x.excerpt:
            g["sources"].append({"source":x.source,"relation":x.relation,
                    "verbatim":norm(x.claim) in norm(x.excerpt)})
    for g in groups.values():
        links={x["relation"] for x in g["sources"]}
        g["assessment"]=("conflicting" if {"supports","contradicts"}<=links else
            "challenged" if "contradicts" in links else
            "supported_by_supplied_evidence" if "supports" in links else "unresolved")
    return {"claims":list(groups.values()),"summary":dict(Counter(x["assessment"] for x in groups.values())),
            "basis":"Source relations supplied by caller. Verbatim matches do not establish truth."}

def proof(items):
    rows=[]
    for x in items:
        status="missing" if not x.artifact or x.observed is None else (
               "matched" if x.expected.strip()==x.observed.strip() else "mismatch")
        rows.append({"requirement":x.requirement,"artifact":x.artifact,"status":status})
    return {"checks":rows,"all_matched":all(x["status"]=="matched" for x in rows),
            "basis":"Exact comparison of supplied observations. Artifacts are references only."}

PATTERNS=[
    ("credential",r"(?i)\b(?:password|passcode|authorization|api[_ -]?key|secret|access_token)\s*[:=]\s*[^\n]+"),
    ("credential",r"(?i)\b(?:bearer\s+|sk-|ghp_|github_pat_|eyJ)[\w.~+/=-]{6,}"),
    ("email",r"[\w.+-]{1,128}@[\w.-]+\.\w+"),
    ("number",r"(?<!\w)\+?\d(?:[ ()-]*\d){9,18}(?!\w)"),
    ("private_key",r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*"),
]
def redact(body):
    counts=Counter()
    for kind,pat in reversed(PATTERNS):
        body,n=re.subn(pat,"["+kind.upper()+"]",body)
        if n: counts[kind]+=n
    return {"redacted":body,"detected":dict(counts),
            "limit":"Pattern filter only. Review before sharing. Input already reached Smart Brain."}

def review(body,required,perspectives):
    flags=re.findall(r"(?i)\b(?:everyone|always|never|obviously|guaranteed|nobody|all men|all women)\b|100%|हमेशा|हर कोई|सब लोग",body)
    n=r"(-?\d{1,16}(?:\.\d{1,8})?)"
    calculations=[]
    with localcontext() as ctx:
        ctx.prec=60
        for line in body.splitlines():
            m=re.fullmatch(r"\s*"+n+r"\s*([+*/×÷−-])\s*"+n+r"\s*=\s*"+n+r"\s*",line)
            if not m: continue
            a,op,b,c=m.groups()
            x,y=Decimal(a),Decimal(b)
            value= x+y if op=="+" else x-y if op in "-−" else x*y if op in "*×" else x/y if y else None
            calculations.append({"equation":line.strip(),"computed":str(value) if value is not None else "undefined",
                                 "exact_match":(Decimal(c)*y==x if op in "/÷" and y else value==Decimal(c))})
    def absent(items): return [x for x in items if norm(x) not in norm(body)]
    return {"missing_phrases":absent(required),"missing_viewpoint_terms":absent(perspectives),
            "language_to_review":flags[:30],"arithmetic":calculations[:30],
            "limits":"Signals only. Arithmetic checks standalone binary equations, exact decimal comparison."}

def prompt(goal,context,output,constraints,criteria):
    parts=[("Goal",goal),("Context",context),("Output",output),("Constraints",constraints),("Success criteria",criteria)]
    gaps=[k for k,v in parts if not v or not v.strip()]
    if not goal.strip(): raise ValueError("Provide a goal")
    return {"draft":"\n".join(k+" — "+v.strip() for k,v in parts if v and v.strip()),
            "missing":gaps,"clarify_if_material":next((q for k,q in [
              ("Goal","What outcome do you want?"),("Context","Who is this for?"),
              ("Constraints","Are there hard limits?"),("Output","What should the result look like?"),
              ("Success criteria","How will you check the result?")] if k in gaps),None)}

def compare(options,required,input_tokens,output_tokens,budget):
    rows=[]
    for x in options:
        missing=[s for s in required if norm(s) not in norm(x.answer)]
        cost=None
        if x.input_per_million is not None and x.output_per_million is not None:
            cost=round(x.fixed_cost+(input_tokens*x.input_per_million+output_tokens*x.output_per_million)/1e6,10)
        rows.append({"name":x.name,"missing":missing,"estimated_cost":cost,
                     "within_budget":None if budget is None or cost is None else cost<=budget})
    eligible=[r for r in rows if not r["missing"] and r["estimated_cost"] is not None and r["within_budget"] is not False]
    return {"comparison":rows,"lowest_known_cost_meeting_phrases":min(eligible,key=lambda r:r["estimated_cost"])["name"] if eligible else None,
            "limits":"One caller-specified currency. Phrase coverage is not factual accuracy. No model or billing API called."}

def simulate(options):
    results=[]
    for s in options:
        margin=Decimal(str(s.value_per_unit))-Decimal(str(s.cost_per_unit))
        fixed=Decimal(str(s.overhead))
        units=Decimal(str(s.units))
        if units<0: raise ValueError("Units must be nonnegative")
        results.append({"name":s.name,"net":str(units*margin-fixed),
                        "break_even_units":math.ceil(fixed/margin) if margin>0 else None})
    return {"scenarios":results,"basis":"Constant unit values and costs. No probability or prediction."}

def reconcile(rows,required):
    data={}
    for x in rows:
        data.setdefault(x.document,{}).setdefault(norm(x.key),[]).append([x.value,x.location])
    keys=set(norm(k) for k in required)
    for row in data.values(): keys.update(row)
    issues=[]
    for k in sorted(keys):
        vals={d:row.get(k,[]) for d,row in data.items()}
        unmatched=len({norm(v) for pairs in vals.values() for v,_ in pairs})>1
        missing=[d for d,v in vals.items() if not v]
        if missing or unmatched: issues.append({"key":k,"missing":missing,"differs":unmatched,"entries":vals})
    return {"issues":issues,"documents":list(data),"basis":"Only extracted fields and locations supplied by caller."}

def parse_export(raw):
    """Small plain text, normalized, ChatGPT, Gemini or Claude excerpts. Avoid discarded branches."""
    try:
        data=json.loads(raw) if raw.strip().startswith(("{","[")) else raw.splitlines()
    except (ValueError,RecursionError):
        raise ValueError("Use a complete JSON excerpt or plain lines") from None
    if isinstance(data,dict) and "mapping" in data:
        messages=[]
        cursor=data.get("current_node")
        seen=set()
        while cursor:
            if not isinstance(cursor,str) or cursor in seen: raise ValueError("Invalid chat path")
            seen.add(cursor)
            node=data["mapping"][cursor]
            if node.get("message"): messages.append(node["message"])
            cursor=node.get("parent")
        data=messages[::-1]
    elif isinstance(data,dict):
        data=data.get("messages",data.get("chat_messages",[data]))
    if not isinstance(data,list): raise ValueError("Expected messages or plain lines")
    result=[]
    for i,item in enumerate(data):
        if isinstance(item,str): role,body="unknown",item
        elif isinstance(item,dict):
            role=item.get("role") or item.get("sender") or (item.get("author") or {}).get("role","unknown")
            if role not in ("user","human","assistant","model","unknown"): continue
            body=item.get("text") or item.get("content") or item.get("parts") or item.get("title")
            if isinstance(body,dict): body=body.get("parts",[])
            if isinstance(body,list):
                body="\n".join(v if isinstance(v,str) else str(v.get("text","")) for v in body if isinstance(v,(str,dict)))
        else: continue
        if not isinstance(body,str) or not body.strip(): continue
        safe=redact(body.strip())
        result.append({"index":i,"role":role,"preview":safe["redacted"][:2000],"truncated":len(safe["redacted"])>2000,
                       "detected":safe["detected"]})
    if not result or len(result)>30: raise ValueError("Provide 1 to 30 supported messages per preview")
    return result

def parse_safe(raw):
    try: return parse_export(raw)
    except (KeyError,TypeError,AttributeError,IndexError,RecursionError):
        raise ValueError("Unsupported export structure") from None

def import_chat(b,raw,selected,source):
    import hashlib
    rows={r["index"]:r for r in parse_safe(raw)}
    if len(set(selected))!=len(selected) or any(i not in rows or rows[i]["truncated"] for i in selected):
        raise ValueError("Select unique complete messages from the preview")
    if redact(source)["detected"]: raise ValueError("Use a non-sensitive source label")
    out=[]
    for i in selected:
        row=rows[i]
        tag=source+" / "+row["role"]
        key=hashlib.sha256(json.dumps([tag,row["preview"]]).encode()).hexdigest()
        # One transaction, re-read after each insert to handle repeated lines.
        item=b.save(row["preview"],"document",Details(source=tag,key="import."+key))
        if item["result"] not in ("saved","already_saved"):
            raise ValueError("Import conflict. Batch cancelled")
        out.append({"index":i,**item})
        b=type(b)(b.m,b.ns)
    return {"records":out,"kind":"untrusted document"}

def queue(b,horizon):
    from .intelligence import now
    t=now()
    tasks=[r for r in b.live if r["type"] in ("task","goal") and r["state"]!="done"]
    tasks.sort(key=lambda r:(r["due"] or float("inf"),-r["ts"]))
    alerts=[]
    for r in tasks:
        flags=[]
        if r["state"]=="blocked": flags.append("blocked")
        if r["due"] and r["due"]<=t+horizon*86400: flags.append("overdue" if r["due"]<t else "due_soon")
        if flags: alerts.append({"id":r["id"],"task":r["text"],"flags":flags})
    return {"alerts":alerts[:25],"alert_count":len(alerts),
            "next_open":next((r for r in tasks if r["state"]=="open"),None),
            "mode":"on demand, no scheduled job created"}

def plan_run(b,steps):
    """Run only explicitly selected, read-only project checks."""
    result={}
    for step in dict.fromkeys(steps):
        if step=="resume": result[step]=b.overview()
        elif step=="alerts": result[step]=queue(b,7)
        elif step=="profile":
            result[step]=[{"id":r["id"],"preference":r["text"],"key":r["key"],"source":r["source"]}
                          for r in b.live if r["type"]=="rule"][:24]
        elif step=="review":
            result[step]={"expired_ids":[r["id"] for r in b.active if r["id"] not in b.live_ids],
                "unconfirmed_ids":[r["id"] for r in b.live if r["type"]=="assumption"],
                "open_without_due":[r["id"] for r in b.live if r["type"]=="task" and r["state"]!="done" and not r["due"]]}
    return {"completed":list(result),"results":result}
